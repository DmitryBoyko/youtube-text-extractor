# YouTube Text Extractor

Turn a YouTube video into a readable transcript on Windows. Paste a link, choose a language, and copy the text or save it as a UTF-8 `.txt` file. The app checks YouTube captions first. If the original speech has no usable captions, it can transcribe the audio on your PC.

**[Download for Windows x64 (.exe)](https://github.com/DmitryBoyko/youtube-text-extractor/releases/latest/download/YoutubeTextExtractor-windows-x64.exe)** · [Portable ZIP](https://github.com/DmitryBoyko/youtube-text-extractor/releases/latest/download/YoutubeTextExtractor-windows-x64.zip) · [Release history](https://github.com/DmitryBoyko/youtube-text-extractor/releases)

## Get your first transcript

1. Run the self-extracting EXE and choose a folder, or unpack the portable ZIP. Open `YoutubeTextExtractor.exe` inside the extracted folder. Keep the files together. Both downloads include Python and the media tools.
2. Paste a video link and wait for its title and language list to appear. Standard YouTube links, Shorts, and `youtu.be` links are supported.
3. Choose a language under **Язык текста** (Text language), then click **Получить текст** (Get transcript). To keep a copy of the video as well, select **Также сохранить видео** (Also save video) first.
4. Check the language and source above the transcript. Click **Копировать всё** (Copy all) or **Сохранить TXT** (Save TXT). You can also select and copy an individual passage.

The desktop interface is in Russian. Transcript languages depend on the video.

## How language selection works

| Available source | What the app does |
| --- | --- |
| Creator-provided captions | Downloads the caption track in the selected language. Only the captions are needed for text export. |
| YouTube automatic captions | Tries the automatic track if creator captions in that language are missing or unusable. |
| YouTube auto-translation | Requests the translated track when YouTube offers the selected language for that video. |
| Local speech recognition | With **Язык оригинала** (Original language) selected, transcribes the audio when there are no suitable captions. If a listed track fails to download, the app asks before switching to local transcription. |

For example, an English interview can yield a Russian transcript if YouTube offers Russian captions or a Russian translation. Local speech recognition produces English text from the English audio.

Local transcription uses the multilingual `small` model with faster-whisper on the CPU. The first run asks before downloading the model (about 500 MB). Later runs reuse it from `%LOCALAPPDATA%\YoutubeTextExtractor\models`. Caption downloads work without the model.

## Run from source

On Windows x64, install Python 3.12 with Tkinter and the Python launcher. Put `ffmpeg.exe` and `ffprobe.exe` on your `PATH`. Create a `tools` folder at the repository root and place the Windows x64 copies of `yt-dlp.exe` and `deno.exe` inside it. The release was tested with yt-dlp 2026.12.06 and Deno 2.9.8. [yt-dlp downloads](https://github.com/yt-dlp/yt-dlp/releases) · [Deno downloads](https://github.com/denoland/deno/releases) · [FFmpeg downloads](https://ffmpeg.org/download.html)

From the repository root in PowerShell, run:

```powershell
py -3.12 -m pip install -r requirements.txt
.\run.bat
```

### Command line

List the languages available for a video, then request one by its code. These examples use the same video so you can compare the list with the result.

```powershell
$url = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
.\run.bat --url $url --info-only
.\run.bat --url $url --lang ru --save-txt transcript.ru.txt
```

Use `--lang original` for the spoken language. Add `--save-video-dir .\videos` to keep the video. For unattended runs, `--yes` accepts confirmation prompts, including the first model download.

### Test and build

```powershell
py -3.12 -m unittest discover -s tests -v
py -3.12 -m pip install pyinstaller
.\scripts\build.ps1
```

The test suite includes desktop clipboard checks and live YouTube requests. The build script uses Python 3.12 from its default per-user installation directory and writes the portable ZIP to `dist\YoutubeTextExtractor-windows-x64.zip`.
