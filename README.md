# YouTube Text Extractor

Одно окно: вставьте ссылку YouTube, выберите язык, нажмите **Получить текст**. При необходимости включите **Также сохранить видео**.

## Готовое приложение для Windows x64

Скачайте `YoutubeTextExtractor-windows-x64.zip` из раздела [Releases](https://github.com/DmitryBoyko/youtube-text-extractor/releases), распакуйте архив целиком и запустите `YoutubeTextExtractor.exe`.

## Запуск из исходников

Установите Python 3.12 x64 и зависимости командой `py -3.12 -m pip install -r requirements.txt`. Добавьте FFmpeg и ffprobe в PATH. Создайте папку `tools` и положите туда `yt-dlp.exe` и `deno.exe` для Windows x64. Проверенная сборка использует yt-dlp 2026.12.06 и Deno 2.9.8. [Релизы yt-dlp](https://github.com/yt-dlp/yt-dlp/releases) · [Релизы Deno](https://github.com/denoland/deno/releases)

```bat
run.bat
```

или:

```bat
set PYTHONPATH=src
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m yte
```

CLI для проверки:

```bat
run.bat --url "https://www.youtube.com/watch?v=VIDEO_ID" --info-only
run.bat --url "https://www.youtube.com/watch?v=VIDEO_ID" --lang ru --save-txt out.txt --yes
```

Модель `faster-whisper small` (CPU INT8) скачивается только при первом распознавании в `%LOCALAPPDATA%\YoutubeTextExtractor\models`.

Для сборки портативного ZIP установите PyInstaller командой `py -3.12 -m pip install pyinstaller` и выполните `powershell -File scripts\build.ps1`.
