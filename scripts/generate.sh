#!/usr/bin/env sh
ssc-gen generate python ./dev/extractors -L lxml --http-client httpx2 --http-io async -R -o ./anicli_api/extractors/_parsers
ssc-gen generate python ./dev/providers -L lxml --http-client httpx2 --http-io async -R -o ./anicli_api/providers/_parsers