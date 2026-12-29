# reed

A calm library and reader for PDFs, e-books, comics and images. Your folders are stars in a night sky;
open one and its files come out in boxes around it. The reader shows only the pages.

## Choose yours

| | 🐧 Linux | 🤖 Android |
|---|---|---|
| **For** | Computers with Arch-based Linux (Arch, CachyOS, …) | Phones and tablets, Android 8 or newer: one app that fits itself to the screen |
| **Download** | [**reed-linux.tar.gz**](https://github.com/OnlyKazom/reed/releases/latest/download/reed-linux.tar.gz) | [**reed.apk**](https://github.com/OnlyKazom/reed/releases/latest/download/reed.apk) |
| **Install** | Unpack it where you want to keep it, then run `./install.sh` in it | Open it on the phone or tablet, and allow installing from that app once |
| **More** | [What it does, how to use it](linux/README.md) | [What it does, how to use it](android/README.md) |
| **Its own extras** | PowerPoint files, keyboard shortcuts, game controller | Pen notes and highlights, handwriting to text, drawing with a finger |

Both open PDF, XPS, EPUB, MOBI, FB2, CBZ and pictures, remember your place in every file, and translate selected text
into Arabic. They can keep the same library in sync through [a small server](linux/DEVELOPING.md) you run at home.

## The code

[`linux/`](linux) is the Linux app (Python, PySide6) and [`android/`](android) the Android app (Kotlin, Jetpack Compose).
How to build and test each one is in its `DEVELOPING.md`.
