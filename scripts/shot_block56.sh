#!/bin/bash
CHROME='C:\Users\anelk\AppData\Local\ms-playwright\chromium_headless_shell-1259\chrome-headless-shell-win64\chrome-headless-shell.exe'
PAGE='file:///C:/Users/anelk/Desktop/nottra-quant/site/grafico_intraday.html'
OUT="C:/Users/anelk/Desktop/nottra-quant/docs/block56/$1.png"
"$CHROME" --headless --disable-gpu --screenshot="$OUT" --window-size="$2" "$PAGE"
