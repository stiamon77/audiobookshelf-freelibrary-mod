What a book says until its files are downloaded. FLAC, 12000 Hz, mono, 16 bits (only the upper 9 are used, which makes the files four times smaller); `LANGUAGE-wait` while the book
is on its way, `LANGUAGE-ask` when nothing is downloaded by itself. A new language needs two such files.

Spoken by Piper (https://github.com/OHF-Voice/piper1-gpl), voices `ru_RU-denis-medium` and `en_US-joe-medium`,
both made from recordings released under CC0 (https://github.com/OHF-Voice/voice-datasets).

From any recording: `ffmpeg -i words.wav -ar 12000 -ac 1 -c:a flac -compression_level 12 -frame_size 1152 xx-wait.flac`.
