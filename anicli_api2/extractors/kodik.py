from base64 import b64decode
import re
from typing import Any
from urllib.parse import urlsplit

from anicli_api2.exceptions import APIExtractorError
from anicli_api2.extractors._parsers import kodik_parser as p
from anicli_api2.extractors.base import VideoExtractor
from anicli_api2.models import Source, Video


class Kodik(VideoExtractor):
    URL_PATTERN = re.compile(
        r"""
        https?://(?:www\.)?
        \w{5,32}\.\w{2,6}/  # known domains: 'kodik.ru', 'anivod.ru'
        (?:serial?|season|video|film)/  # known path
        \d+/\w+/  # video path
        \d{3,4}p  # quality
        """,
        re.X,
    )
    # может изменяться, проверять через запрос к js скрипту
    API_PATH: str = "/ftor"
    API_CONSTS_PAYLOAD: dict[str, Any] = {"bad_user": False, "info": {}, "cdn_is_working": True}

    # player js pattern
    # API endpoint хранится как base64 строка
    # нужен если он изменится
    RE_API_PATH = re.compile(r"\$\.ajax[^)]+atob\([\"\'](\w+=)[\'\"]\)")

    RE_CACHE_MANIFEST_ERROR = re.compile(r'<div class="message">(.*?)</div>')

    async def extract(self, source: str | Source) -> list[Video[dict[str, Any]]]:
        if isinstance(source, Source):
            source_url = source.url
            req_headers = source.headers or None
            req_cookies = source.cookies or None
        else:
            source_url = source
            req_headers = None
            req_cookies = None

        response = await self.client.get(source_url, headers=req_headers, cookies=req_cookies)

        # kodik backend bug
        # Spotted in 'Cyberpunk: Edgerunners' ep5 Anilibria dub
        # https://kodik.info/seria/1051016/af405efc5e061f5ac344d4811de3bc16/720p
        if response.status_code == 500 and "An unhandled lowlevel error occurred" in response.text:
            raise APIExtractorError(
                f"[kodik] returns 'An unhandled lowlevel error occurred' with {response.status_code} status code."
                f" It's kodik issue, not anicli-api."
            )
        # deleted video
        # https://kodik.info/seria/310427/09985563d891b56b1e9b01142ae11872/720p
        # Вайолет Эвергарден: День, когда ты поймешь, что я люблю тебя, обязательно наступит
        # Violet Evergarden: Kitto "Ai" wo Shiru Hi ga Kuru no Darou
        if bool(re.search(r'<div class="message">Видео не найдено</div>', response.text)):
            raise APIExtractorError(
                f"[kodik] video deleted. {response.status_code} status code. It's kodik issue, not anicli-api."
            )

        page = p.PageMainKodikMin(response.text).parse()

        # может быть разный netloc
        netloc = urlsplit(source_url).netloc
        url_api = "https://" + netloc + self.API_PATH

        payload = dict(page["api_payload"])
        payload.update(self.API_CONSTS_PAYLOAD)

        api_headers = {
            "origin": f"https://{netloc}",
            "referer": source_url,
            "accept": "application/json, text/javascript, */*; q=0.01",
        }

        resp2 = await self.client.post(
            url_api,
            data=payload,
            headers=api_headers,
            cookies=req_cookies,
        )
        # ранее API endpoint менялся если такое произойдет
        # делаем дополнительный запрос на script файл плеера
        if not resp2.is_success:
            url_script = "https://" + netloc + page["player_js_path"]
            resp_script = await self.client.get(url_script, headers=req_headers, cookies=req_cookies)
            match = self.RE_API_PATH.search(resp_script.text)
            if not match:
                raise APIExtractorError("[kodik] failed to extract API path from player script.")
            path = b64decode(match[1]).decode()
            # sideeffect для небольшой оптимизации чтобы не делать еще один запрос
            Kodik.API_PATH = path
            # вторая попытка. если скрипт не меняли, то должно пройти
            url_api = "https://" + netloc + self.API_PATH
            resp2 = await self.client.post(
                url_api,
                data=payload,
                headers=api_headers,
                cookies=req_cookies,
            )
        # очередной баг который произошел во время эксплуатации
        # API запрос на https://kodikplayer.com/ftor возвращал код 500 со страницей:
        # <head>
        #   <title>Error</title>
        # ...
        # </head>
        # <body>
        #   <div style="height: 100%;" class="promo-error">
        #    ...
        #   <div class="promo-error-box">
        #       <div class="message">Кэш: Ошибка манифеста</div>
        #   </div>
        #   </div>
        if not resp2.is_success and "text/html" in resp2.headers.get("content-type", ""):
            msg_error = self.RE_CACHE_MANIFEST_ERROR.search(resp2.text)
            if msg_error:
                msg = f"[kodik]: '{msg_error[1]}' API returns 500 status wout json response, try later extract this video. It's kodik issue, not anicli-api."
            else:
                msg = "[kodik]: API returns 500 status wout json response, try later extract this video. It's kodik issue, not anicli-api."
            raise APIExtractorError(msg)

        # извлечение
        links = resp2.json()["links"]
        # в старых тайтлах как 'One peace!' или 'Evangelion' может отсутствовать 720p или 480p
        if links.get("720"):
            return [
                # в ранних endpoints для ключа "720" возвращало 480 качество, не проверял актуальность
                Video(
                    format="m3u8",
                    quality=720,
                    url=self._decode_url(links["720"][0]["src"]).replace("/480.mp4:", "/720.mp4:"),
                ),
                Video(format="m3u8", quality=480, url=self._decode_url(links["480"][0]["src"])),
                Video(format="m3u8", quality=360, url=self._decode_url(links["360"][0]["src"])),
            ]
        elif links.get("480"):
            return [
                Video(format="m3u8", quality=360, url=self._decode_url(links["360"][0]["src"])),
                Video(format="m3u8", quality=480, url=self._decode_url(links["480"][0]["src"])),
            ]
        # OMG :O
        return [Video(format="m3u8", quality=360, url=self._decode_url(links["360"][0]["src"]))]

    @staticmethod
    def _decode_url(url_encoded: str) -> str:
        # на момент реализации (7.03.25) kodik использует для шифрования вариацию шифра Цезаря ROT-13
        # если декодер сломается - попробуйте подобрать новые значения для этого шифра
        # только потом мучайтесь, страдайте и реверсите js скрипт плеера как кодируются ссылки
        if url_encoded.endswith(".m3u8"):
            return url_encoded if url_encoded.startswith("https") else f"https:{url_encoded}"

        base64_url = ""
        for char in url_encoded:
            if char.isupper():
                base64_url += chr((ord(char) - 65 + 18) % 26 + 65)
            elif char.islower():
                base64_url += chr((ord(char) - 97 + 18) % 26 + 97)
            else:
                base64_url += char
        if not base64_url.endswith("=="):
            base64_url += "=="
        decoded_url = b64decode(base64_url).decode()
        return decoded_url if decoded_url.startswith("https") else f"https:{decoded_url}"

