# ssc-gen generate -R -t py-lxml -o "anicli_api/player/parsers" --http-client httpx dev/player
# ssc-gen generate -R -t py-lxml -o "anicli_api/source/parsers" --http-client httpx dev/src

# TODO: in release rename player to extractors
# TODO: in release rename src to providers
ssc-gen generate python .\dev\player -L lxml --http-client httpx2 --http-io async -R -o .\anicli_api2\extractors\_parsers
ssc-gen generate python .\dev\src -L lxml --http-client httpx2 --http-io async -R -o .\anicli_api2\providers\_parsers
