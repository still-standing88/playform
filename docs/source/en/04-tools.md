[← 3. Customization and Options](03-customization-options.md) | [Table of Contents](documentation.md#table-of-contents) | [5. Legal →](05-legal.md)

---

# 4. Tools

Open the **Tools** menu and choose what you want to do:

| Task | Tool |
|---|---|
| Convert files or apply a sequence of audio effects | [Batch Converter](#411-batch-converter) |
| Extract audio, video, or still images | [Media Extractor](#412-media-extractor) |
| Create a video thumbnail | [Thumbnail Generator](#413-thumbnail-generator) |
| Build an audiobook, split it into chapters, or change its cover | [M4B Tools](#42-m4b-tools) |
| Convert subtitles or adjust their timing and text | [Subtitle Tools](#43-subtitle-tools) |
| Change an audio file's title, artist, album, or other tags | [Tag Editor](#44-tag-editor) |
| Read text aloud or save it as speech | [Speech Converter](#45-speech-converter) |
| Record microphones, cameras, screens, or application audio | [Multi Device Capture](#46-multi-device-capture) |
| Turn recorded speech into text | [Audio Transcription](#47-audio-transcription) |
| Read logs when something goes wrong | [Other Tools](#48-other-tools) |

You can keep one tool open at a time. **Hide** lets you return to the player while the tool stays open; use the **Show** button in the top-right corner of the menu bar to bring it back. Recordings and background jobs continue while hidden. Reading text aloud in Speech Converter stops when you hide it. Stop or finish a running job before choosing **Close**.

The conversion, extraction, thumbnail, and audiobook tools need FFmpeg 6 or later. Multi Device Capture needs MediaCap, and also FFmpeg when recording more than one video source. Install missing utilities through **Options > Get/Update Utilities…**. If you already have them, set their locations in [Preferences > Advanced > Utility Paths](03-customization-options.md#advanced-tab).

---

## 4.1. FFmpeg Tools

### 4.1.1. Batch Converter

Open **Tools > FFmpeg Tools > Batch Converter…** to convert several files with the same settings. You can also apply audio edits and filters as part of the conversion.

#### Convert a batch

1. In **Source**, choose **Add Files…** or **Add Folder…**. For a folder, choose which formats to include and whether to include subfolders.
2. In **Convert**, choose **Audio** or **Video**, then select the output format. Leave sample rate, resolution, or frame rate at **Keep Original** unless you want to change them.
3. If you want audio effects, add them in **Processing**. They run in the order shown. Double-click a step to change its settings, or right-click to move or remove it.
4. In **Destination**, choose whether to save beside the originals or in another folder. When using another folder, **Preserve subfolder structure** keeps the layout of folders you added recursively.
5. Choose **Start conversion**. If a recipe is active, choose **Review batch…**, check the results, then choose **Start batch**.

Leave **Delete original files** and **Overwrite existing files** off when you want to keep your sources and earlier conversions. Deleting originals happens after a successful conversion. An output path that would replace its own input is skipped; existing output files are skipped unless you allow overwriting.

The progress window lists each file's result and has a **Live Log** tab for details. **Pause** waits between files; **Cancel** stops the batch after the current file. Use **When finished** to choose whether you receive a system tray notification.

#### Choose quality and effects

Audio formats include MP3, Ogg Vorbis, Opus, AAC, M4A, M4B, FLAC, WAV, AIFF, WMA, AC-3, WavPack, MP2, AMR-NB, and ALAC. The available quality controls depend on the format. Lossless formats offer bit depth where supported; formats with variable bit rate offer a quality setting. **Codec Options** contains the encoder's extra settings.

Video output choices include MP4/H.264, MKV/H.264, WebM/VP9, AVI/MPEG-4, and MOV/H.264. You can change the resolution, video bit rate, and frame rate.

In **Processing**, use **Add Edit…** for changes such as volume, normalization, silence removal, fades, trimming, and reverse audio. Use **Add Filter…** for equalizers, compression, limiting, noise gates, pitch or speed changes, delay, echo, reverb, and modulation effects. Convolution reverb needs an impulse-response audio file: a recording used to give the sound a particular room or reverb character.

#### Save a preset

To reuse your **Convert** settings and **Processing** effects, enter a name in **Preset** and choose **Save**. Select that name to load it again. **Delete** removes the saved preset. Source files and destination folders are not included.

#### Recipes

A recipe lets you name and reuse an ordered list of audio effects. Unlike a preset, it can keep disabled steps and notes, and it lets you decide whether to include the output format.

To make one from your effects:

1. Add a source file so you can listen to a preview.
2. Choose **Create recipe…**, or open **More > Create from current effects…** in the Recipe row. To start without effects, choose **More > Start with a blank recipe…**.
3. Enter a name. Under **Add an effect**, search or choose a category, select an effect, and choose **Add step**. Effects with settings open a form before they are added.
4. In **Processing order**, select a step to edit, disable, move, or remove it. **More** offers notes, duplication, and clearing the list; **Undo** reverses the last step change.
5. Under **Output format**, keep the format selected in Convert or include it in the recipe.
6. Choose **Apply once** to use the recipe for this session, or **Save and apply** to keep it for another batch.

Choosing a saved recipe opens it for review before applying it. Use **Edit recipe…** to change the active recipe. Choose **No recipe**, or **More > Turn off and restore previous settings**, to return to the effects and format you had before applying it. Loading a preset also turns off the active recipe.

**Preview…** compares the first 15 seconds of a source with and without the effects. Choose **Play original** and **Play processed** to listen. This preview uses stereo WAV before final encoding, so it does not demonstrate any quality loss from your chosen output format. Some normalization steps need to analyze the whole source before the preview is ready.

With a recipe active, **Review batch…** checks the sources, effects, output names, and required files. Review the ready, skipped, and error results before choosing **Start batch**. If you enabled overwriting or deleting originals, you must confirm those changes here.

Recipe effects use the first audio stream. In video output, trimming or changing the audio speed can put sound out of sync because the video timing stays unchanged. Check the preview and save to another folder before replacing files.

Use **More > Export recipe…** to share a recipe as a JSON file, and **Import recipe…** to load one. After importing convolution reverb, edit that step to select its impulse-response file again.

If a recipe cannot run, read the message beside the affected file or step. Disable or remove unavailable effects, select missing impulse-response files, or check that your FFmpeg installation includes the required filter or encoder. **Details…** in the editor shows the processing order and output settings.

### 4.1.2. Media Extractor

Open **Tools > FFmpeg Tools > Media Extractor…** to save audio, video, or images from one file.

1. Browse to the **Source File**.
2. Choose **Audio**, **Video**, or **Images**.
3. Set the options for your choice, as described below.
4. Choose **Extract**, then select an output folder.

For **Audio**, choose a format and quality as you would in Batch Converter. To extract part of the file, enter a **Start time** and an **End or duration**. A value such as `00:01:30` means an end position; `90` means a duration of 90 seconds. The output name ends in `_audio`.

For **Video**, leave **Keep the original video encoding** checked to copy the video without recompressing it. Uncheck it to choose a different format or quality. The output name ends in `_video`.

For **Images**, choose all frames, a time range, a set number of images per second, or a single frame. Select PNG, JPEG, BMP, WebP, or TIFF; JPEG and WebP also offer a quality setting. Extracting every frame can create many files, so use a separate output folder.

### 4.1.3. Thumbnail Generator

Open **Tools > Thumbnail Generator…**, select a video, and choose how to pick its thumbnail:

| Frame selection | What it saves |
|---|---|
| **Choose a timestamp** | One PNG at the time you enter. |
| **Choose a frame automatically** | One PNG chosen by FFmpeg's thumbnail filter. |
| **Use scene changes** | Several PNGs from detected scene changes, up to **Maximum images**. A lower threshold detects smaller changes. |

Choose **Create thumbnail…** or **Create thumbnails…**, then select an output folder.

---

## 4.2. M4B Tools

Use **Tools > M4B Tools** for chaptered audiobooks. **Audiobook Tools** works on one book; **Audiobook Combiner** brings several books or recordings together.

### 4.2.1. Audiobook Tools (Bind / Split / Slide / Labels / Cover)

Open **Tools > M4B Tools > Audiobook Tools (Bind/Split/Slide/Labels/Cover)…** and choose a tab.

#### Make an audiobook with Bind

1. Choose **Folder (sorted)** for files in sorted order, or **Files (manual order)** to add and arrange them yourself.
2. Choose whether to use filenames as chapter titles. If reported durations are inaccurate, enable **Decode durations (slower, more accurate)**.
3. Enter the author, title, date, bit rate, and optional cover image.
4. Choose an output `.m4b` file and select **Bind Audiobook**.

#### Split a book into files

1. In **Split**, select the source audiobook.
2. Choose **By Embedded Chapters**, or **By Detected Silence** if you want breaks based on quiet passages.
3. If needed, limit the start and end times, set a minimum segment length, or add end padding.
4. Choose the output format and quality.
5. Check **Naming Template** and the output folder, then choose **Split Audiobook**.

The default naming template creates a folder for the book and names each file with its chapter number and title. You can also use the listed placeholders for author, narrator, year, and other details. **Include cover art in each segment** copies the book's cover to the split files where supported.

#### Adjust chapter timing

**Chapter timing** is the tab for the operation called Slide in the Tools menu. It rewrites the audiobook you select. Keep a backup before applying changes.

Enter a positive **Time offset** to move chapters later, or a negative value to move them earlier. You can also trim time from the beginning. Choose **Update chapters** and confirm the change.

#### Exchange chapters with Audacity

In **Labels**, choose an audiobook and a label-file path. **Export chapters as labels** saves the markers as an Audacity label-track text file.

To bring edited labels back, select the label file and choose **Import labels as chapters**. This rewrites the selected audiobook; keep a backup before confirming.

#### Change or save cover art

In **Cover**, use **Extract Cover Image** to save the embedded image. To add an image, select it and use **Apply Cover Image**. Save the result to a different file from the source audiobook.

### 4.2.2. Audiobook Combiner (Combine / Metadata Dump)

Open **Tools > M4B Tools > Audiobook Combiner (Combine/Metadata Dump)…**.

In **Combine**, choose your sources:

- **Files (manual order)** lets you add files and arrange them.
- **Filename pattern** finds matching files, for example `C:\Books\*.m4b`.
- **CSV File** reads a list with a required `file` column and optional `title` column. Relative file paths are read from the CSV's folder.

A CSV can begin with metadata lines such as `#title,Collected Stories`. Supported keys include title, author, narrator, genre, year, description, output_path, and cover_path. Fields you fill in under **Metadata overrides (optional)** take precedence over the CSV.

Choose whether to preserve existing chapters, set the output bit rate and file path, then choose **Combine Audiobooks**.

To export chapter information instead, open **Export metadata**, add files or folders, choose an output CSV path, and select **Export metadata to CSV**.

---

## 4.3. Subtitle Tools

### 4.3.1. Subtitle Converter

Open **Tools > Subtitle Tools > Subtitle Converter…** to change subtitle format or text encoding.

1. Choose **Add Files** and select the subtitle files.
2. Choose an **Output Format**: SRT, ASS, SSA, MicroDVD, JSON, MPL2, TMP, or VTT.
3. Check the detected **Input Encoding**. Leave **Output Encoding** at UTF-8 unless another program needs a different encoding.
4. If needed, enable **Remove miscellaneous events** to remove non-dialogue events, or change **Advanced Format Options** for SRT tags and MicroDVD frame-rate declarations.
5. Choose **Convert subtitles** and select an output folder.

Inputs can be ASS, JSON, SAMI, SMI, SRT, SSA, SUB, TTML, TXT, or VTT. Output files keep the original base name with the selected format's extension. Choose another folder if that name and extension would match a source file.

### 4.3.2. Subtitle Editor

Open **Tools > Subtitle Tools > Subtitle Editor…** to change one subtitle file's timing or text. The editor keeps the input filename and format, so choose a different output folder to keep the original.

1. Choose **Load File** and check **Input File Encoding** if the text looks wrong.
2. In **Timing Editor**, enter a **Shift Time** such as `1.5s` to delay the subtitles or `-1m10s` to move them earlier. Enable **Change frame rate** only when correcting timing for a different video frame rate.
3. In **Text Editor**, choose **Replace text**, **Prefix or suffix**, or **Change Case** if needed.
4. Review the text and times in **Preview**.
5. Choose **Apply changes** and select an output folder.

---

## 4.4. Tag Editor

Open **Tools > Tag Editor…** to change tags in MP3, FLAC, M4A, AAC, AIFF, DSF, OGG, Opus, WAV, or WavPack files. Saving writes the tags to the original audio files.

1. Choose **Add files…** and select your audio files.
2. Select a file in the list to see its tags.
3. Edit the title, artist, album, composer, track and disc numbers, genre, year, comment, or lyrics.
4. Choose **Save Current File** for the selected file, or **Save All Files** for all changed files.

**Remove** takes an entry out of the editing list and leaves the file on disk.

---

## 4.5. Speech Converter

Open **Tools > Speech Converter…** to read text aloud.

1. Type or paste your text. To open a text file, press Ctrl+O or right-click the text box and choose **Open Text File…**.
2. Choose **Voice settings…** to select a language and voice, and adjust volume, speed, or pitch. Available voices depend on your operating system.
3. Choose **Speak** or press F7. Press it again to pause or resume if the voice engine supports pausing. **Stop** or F8 ends speech.

Voice settings are remembered when you close the tool or restart PlayForm. On Windows, **Use SAPI pitch control (XML)** enables the pitch control offered by the SAPI5 voice engine.

To save the speech, choose **Save audio…** or press Ctrl+S, then choose MP3, WAV, OGG, or FLAC. Saving requires Windows SAPI5; reading aloud is also available on other platforms. Formats other than WAV need FFmpeg.

Hiding the tool stops reading aloud. Its shortcuts work while the tool has focus and can be changed in [Manage Hotkeys](03-customization-options.md#speech-converter-shortcuts).

---

## 4.6. Multi Device Capture

Open **Tools > Multi Device Capture…** to record several sources into **one file per recording session**. Audio sources are mixed together. Multiple video sources are saved as separate video tracks in that file, so they are not arranged into a picture-in-picture or grid view.

Install MediaCap through **Options > Get/Update Utilities…** before opening the tool. Recording more than one video source also needs FFmpeg to combine the video tracks.

### Set up a recording session

1. Choose **New…** in the **Session** area, enter a name, and select an output folder. You can also start with **Untitled session**; adding its first source saves it automatically.
2. Set an **Audio-only format** and a **Video format**. The recording uses the video format when an enabled video source is available; otherwise it uses the audio-only format.
3. Choose **Add source…** and follow the steps below. Repeat for each source.
4. Check the sources you want to record. **Save to** shows the output folder, and the summary shows the selected source count and output format.
5. Choose **Check devices** if you have connected, disconnected, or changed a device.

Use **Edit session…** to change the name, output folder, or formats. **More** offers **Duplicate session** and **Delete session…**. Deleting a session keeps its recorded files.

Audio-only formats are M4A, WAV, FLAC, MP3, and Opus. Video formats are MKV, MP4, and WebM. MKV is the default for sessions with video; WAV is the default for audio alone.

### Add and check a source

Microphone preview can play through your speakers. Use headphones to avoid feedback. The source wizard has three pages:

1. **Choose a capture source:** select its type and device, then give it a name you will recognize. Use **Refresh** after connecting a device or opening a window.
2. **Capture and encoding settings:** leave the defaults to start, or adjust audio gain and quality, camera settings, or video size, frame rate, and quality.
3. **Preview:** check **Preview this source** to see the video or check audio activity before saving it.

The source types offered depend on your platform and MediaCap's capabilities:

| Source | What it records |
|---|---|
| **Audio input** | A microphone or another input device. |
| **Audio output** | Sound playing through an output device. |
| **Application audio** | Audio from a selected application process. |
| **Microphone and system mix** | A microphone and system output, with separate gain controls. |
| **Camera** | A camera feed. |
| **Monitor** | A whole screen. |
| **Window** | One available window. |

For a mixed audio source, choose the microphone and system output on the settings page. Avoid adding the same system audio again as another source, or it can be recorded twice.

Select a source and choose **Edit source…** to change its settings. Uncheck it to leave it out of the next recording, or choose **Remove** to take it out of this session. The source's context menu also offers duplication and deletion from every session.

### Record, pause, and save

Choose **Start capture**. Recording status, elapsed time, and the source list stay in the same window.

- **Pause** pauses the recording; **Resume** continues it. Paused time is excluded from the recording.
- **Stop and save** finishes the file. Wait for the saved-path message before closing the tool.
- **Hide** lets the recording continue while you use the main player. Restore it with **Show Multi Device Capture** in the menu-bar corner.

Setup controls are unavailable during recording. Use the status beside each source to check whether it started or reported an error. If one source cannot start, check which other sources are recording before continuing.

Each recording gets a filename based on the session name, date, time, and a unique suffix. With multiple video tracks, finalizing can take a little longer. If combining them fails, the error gives the folder containing the recordings so you can recover them.

The default output folder is `captures` inside your system's Videos folder. **Settings…** lets you change defaults for new sessions and sources, and choose whether to receive a completion notification. Existing sessions have their own output folder and formats.

The default shortcuts are Ctrl+Alt+R to start, Ctrl+Alt+P to pause or resume, and Ctrl+Alt+S to stop and save. They work while the tool has focus; change them under [Manage Hotkeys](03-customization-options.md#multi-device-capture-shortcuts).

### If a source is missing

Choose **Check devices**, then edit the affected source and select the device again. For window capture, open the window before refreshing. Check the operating system's microphone, camera, or screen-recording permissions if the device is listed but capture fails. Availability of system audio, application audio, and window capture varies by platform.

---

## 4.7. Audio Transcription

Open **Tools > Audio Transcription…** to turn speech in local audio or video files into text. Once a model and the whisper-cli runtime are installed, transcription runs offline on your computer.

### Download a model

1. Open **Settings** in Audio Transcription and choose **Download Models…**.
2. Filter by language if needed. Select a model to read its download size, estimated memory use, and supported languages.
3. Check the model you want. Leave **Include the whisper.cpp CPU runtime** checked if it is offered and you do not already have the runtime.
4. Choose **Download** and wait for it to finish. Return to Settings and select the downloaded model.

Larger models usually need more memory and time. English-only models are for English speech. Multilingual models can detect the language or use your selection; models labeled turbo do not offer translation to English.

If PlayForm cannot download a runtime for your platform, install whisper-cli yourself and select its executable or folder in **Options > Manage Preferences… > Advanced > Utility Paths… > Audio Transcription (whisper-cli)**. Leave the path empty to let PlayForm find a downloaded runtime or one on PATH.

### Choose where models are stored

In the transcription **Settings** tab, leave **Use default model folder** checked to use `bin/models` under [PlayForm's writable home](03-customization-options.md#where-playform-stores-files). The displayed **Models folder** shows the full location.

To use another folder, uncheck that option and browse to it. New model downloads go there, and matching models already in the folder appear in the Model list. Changing the folder does not move existing model files. Models in the older `models/whisper` folder remain available when using the default setting.

The folder choice survives restarts. Paths inside PlayForm's writable home follow that home when it moves; paths to external folders keep their location. A download or transcription already in progress continues using the location it started with.

### Transcribe and save text

FFmpeg is needed to extract audio from video and from formats the runtime cannot read directly. Source files are left unchanged.

1. In **Files**, choose **Add Files…** and select audio or video files. You can also right-click a local file in Explorer or the player and choose **Transcribe…**.
2. In **Settings**, choose the model and **Spoken language**, or leave the language at **Auto**. Enable **Translate speech to English** if your model supports it and you want English output.
3. Choose whether to include segment timestamps or confidence colors.
4. Choose **Transcribe**.
5. In the progress window, open **Results**, select a processed file, review the text, and choose **Save Transcript…** to save a UTF-8 text file.

**Status** shows per-file results; **Output** shows processing messages and errors. There is no pause control. **Cancel** stops the active transcription and the remaining files. After the job ends, **View Results** reopens its results while the tool remains open. Save transcripts you want to keep before starting another batch or closing the tool.

Confidence colors are estimates: red is below 50%, amber is below 80%, and green is 80% or above. They do not measure transcription accuracy. Review names, technical terms, and unclear speech before using the text.

If **Model required** appears, download and select a model, or check the model folder. If **Whisper required** appears, check the runtime path in Preferences. For a failed file, read **Output**; **No speech detected** means the run returned no transcript.

---

<a id="47-other-tools"></a>

## 4.8. Other Tools

### Logs Viewer

Open **Tools > Debug > View Logs…** and select a file on the left. The folder path appears above the file list.

The viewer starts with up to 300 lines. Scroll toward the bottom to load the next group of lines; repeat until you reach the part you need. Text is read-only, but you can select and copy it. The viewer loads content as you scroll rather than following new messages live.

### Debug Console Dock

Use **Tools > Debug > Show Console Dock** to see application messages as they arrive. You can move or float the panel like the Player, and use the same menu item to hide it.

For more detail when troubleshooting, **Tools > Debug > Restart in Debug Mode…** restarts PlayForm with debug output enabled. Save your work before restarting.

---

**Previous:** [← 3. Customization and Options](03-customization-options.md) | **Next:** [5. Legal →](05-legal.md)
