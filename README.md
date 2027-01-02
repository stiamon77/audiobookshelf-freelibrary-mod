# Free Library for Audiobookshelf

[Русская версия](README.ru.md) · [**Android app**](#android-app) · [Releases](../../releases/latest) · [Report a problem](../../issues)

A module for [Audiobookshelf](https://github.com/advplyr/audiobookshelf). You connect a catalog of freely available books to listen to and to read, choose what you like, and get an ordinary library with cards, series, narrators and ratings. The files come from other servers like yours when you need them: everything at once, or a book at a time when you press Play or Read.

![Home page: the list of recordings opens on a card](docs/home-en.jpg)

> **The module itself contains no books.** It works from a catalog, and people [make catalogs of their own](#the-catalog) of what they like. The module is meant for works that may be shared freely. This is an independent project, not a part of Audiobookshelf.

## Android app

**[Download the newest version (.apk)](https://github.com/stiamon77/audiobookshelf-freelibrary-mod/releases/latest/download/free-library-android.apk)** · [what is new](https://github.com/stiamon77/audiobookshelf-freelibrary-mod/releases?q=app-v&expanded=true)

**Free Library for Audiobookshelf** is the official Audiobookshelf app with what this module does: ratings on covers, one card for a book, other recordings, series inside series, your stop list, download to the server. It stands next to the official app and is for Android 7 and newer. The server needs the module 0.11.2 or newer (0.12.0 for reading); without it this is the ordinary app.

Open the downloaded file on the phone and allow the installation. Later the app tells you about new versions and installs them itself.

![The app: shelves with ratings and the page of a book](docs/app-en.jpg)

## Contents

[Android app](#android-app) · [Features](#features) · [Requirements](#requirements) · [Installation](#installation) · [Commands](#commands) · [Browser and phone](#what-works-in-the-browser-and-in-the-phone-app) · [How it works](#how-it-works) · [The catalog](#the-catalog) · [Development](#development)

## Features

### A library from a catalog

- Setup in seven steps in the Audiobookshelf settings: key, catalog, folder, choice of books, downloads, and so on. Each step can be changed later.
- Choose by recording language, genre, subgenre, author or single book. You see how many books it makes and how much space they take.
- With a link, the catalog is checked every hour (or as often as you set): a new version is installed and new books of the chosen genres are added by themselves. If nearly a third of the books or more is suddenly missing from it, the module asks you first. With a file, upload a newer one.
- A big catalog is fine. You see a bar, the speed and the time left; the download can be paused, and after a broken connection or a restart it goes on from the same place. If the catalog is laid out [in parts](#a-big-catalog), a new version brings only what has changed.
- Creating the cards survives interruptions: if Audiobookshelf is restarted or busy, or the power goes off, the work goes on from the same place by itself. Meanwhile the module does not update itself, and a new version of the catalog waits for its turn.
- Authors get portraits and descriptions if the catalog has them. Whatever you have written, chosen or deleted for an author yourself is left alone.
- Your own corrections in the cards are not overwritten by catalog updates.
- Books of your own fit in too: upload them through the usual form or copy them into the folder, and they appear by themselves. Ratings, stop lists and the choice of a recording work for them too, and a book the catalog already has gets your recording as one more voice. They are never shared with other servers, and the module does not delete their files.

### Downloads on demand

- Three ways: all chosen books, only when somebody starts listening, or by hand with the **Download** button.
- A book that is not downloaded yet already has a card with the right length. Press Play, and a voice asks to wait (in English or Russian). The listening position is kept when the real files arrive.
- Everybody except guests may download. Files are deleted only by administrators, and never while somebody is listening.
- The module watches the free space: when it runs low, it removes the files of finished books first. The card, ratings and position stay.
- Covers show whether the files are on the server and how far a download is. Several books can be selected and handled together.

### Choosing books

The button “Choose” above the shelf puts conditions together the way you need:

- length, narrator, genre and subgenre, readers’ rating;
- is there a recording, is there a text, is the book on the server already;
- not started, in progress and finished by you.

Several narrators or genres widen the choice, different kinds of conditions narrow it. Every condition shows how many books it leaves. What is chosen stands above the shelf and is taken off with one press. The usual filter of Audiobookshelf works together with it. The phone app has the same.

![Choosing books](docs/pick-en.jpg)

### Read and listen

- When the catalog has a link to the text of a book, its page has two buttons: **Listen** and **Read**. Each shows where you have stopped.
- On a cover headphones mean that the book can be listened to, a book that it can be read. Colored: on the server already; white: to be downloaded.
- The text is downloaded when somebody presses **Read** and opens by itself. The settings can download all texts beforehand: one takes about a megabyte.
- All recordings of a book share the text, and reading goes on from the same place.
- A book that has only a text stands on the shelf as a card of its own, with one button, **Read**. When the catalog gets a recording of it later, the card stays the same: the text, the place in it, the ratings and the playlists are kept. A catalog may consist of texts only.
- EPUB, PDF, MOBI, AZW3, CBZ and CBR work, and the module turns FB2 into EPUB.

### Several recordings of a book

- A book has one card, and the cover shows how many recordings there are. Point at the card to see all of them with narrator, length and rating, and play any at once.
- Pin the recording you want on the shelf. The administrator can choose one for everybody; your own choice goes first.
- Without a pin, the module decides by itself: what you rated well, what you listened to, the choice of the administrator, ratings, language, downloaded files.

![Page of a book: other recordings, ratings, the path through the series](docs/book-en.jpg)

### Series inside series

- Audiobookshelf keeps all series in one flat list. The module puts them into each other as in the catalog.
- The shelf shows only the outermost series, with the number of the series inside. A series opens as a folding tree, and the pages of authors look the same.
- The page of a book shows the whole path down to its number.

![A series with others inside](docs/series-en.jpg)

### Ratings

- Community ratings come from the catalog. Every listener also rates books and recordings separately, from 1 to 10.
- Narrators get a general rating from all their recordings; series and authors get the average of their books.
- Shelves, series and authors can be sorted by rating.
- Ratings are also written into the description, and tags such as "Rating 8+" work as a filter, so other apps see them too.

### Recommendations

- **You may like:** a shelf on the home page with books similar to those you have finished or rated well. Everything known is added up: what readers name together, the author, the traits, the genre, the words of the annotation, the year, the ratings. Genres alone are enough. Each card says why it is there. Until your taste is known, these are the books rated best.
- **New for you:** the next book of a series, a new book by an author you like, a new recording of a book you know. It fills when the catalog is updated.
- **Similar books:** a row on the page of every book.
- Everything is counted on your server from genres, authors, ratings and what you have heard. Nothing is sent anywhere. One switch in the settings turns it off.

### Books for adults

Books marked 18+ in the catalog are seen only by those whom an administrator allows: **Settings**, **Users**, “Can Access Explicit Content”. By default only administrators are.

### Want to listen

- A button on the page of a book puts it on “Want to listen”, an ordinary playlist. Other apps see it too, and every listener has one of their own.
- At night, at the hour you choose, the module downloads the books of the list to the server, in their order. The hour and the switch are in the settings, “Downloading files”.
- The page of the playlist shows what is ready and what comes at night. A button there downloads everything at once.
- A finished book leaves the list by itself.
- In the morning the Android app tells what has come.

### Stop lists

- Hide a book, an author, a narrator or a genre. Every listener has a list of his own, and administrators also have a common one for all listeners.
- Hidden books disappear from shelves, search and lists. It works through Audiobookshelf's own permissions, not only on the page.
- Add from the menu of a card, from the page of a book or for several selected books. Bring back on the **Stop list** page of your account.

![Adding to a stop list](docs/stoplist-en.jpg)

### Sharing and privacy

- Books come only from other servers (BitTorrent, magnet links), no site is needed. The catalog may have links of two kinds: `magnet_internal`, the files put in order by the keeper of the catalog, goes first, `magnet`, any public torrent, second. Downloaded books are shared while they stay on the disk.
- One edition, one link: every recording has its own, the text of the book has its own, though the files lie in one folder. If a public torrent has many books, the link names the numbers of the files (`&so=0-13`), and only they are downloaded. A book that no link leads to does not appear in the library.
- If Audiobookshelf itself has changed the files of a book (written tags, for example), the book stays. A damaged one is downloaded again.
- When the keeper of the catalog puts in order a book you already have, only what differs is downloaded, and the book is shared under the new link.
- On the disk files get plain names such as `001.mp3`, but they are still shared under the original torrent, without its extra files.
- Press Play on a book that is not on the server yet: it is downloaded and starts by itself. An interrupted download goes on from where it was.
- A book that could not be downloaded is tried again by itself: in 15 minutes, in an hour, then less and less often, for about two weeks.
- One button in the monitor pauses all downloads. What has come stays, the queue waits, sharing goes on.
- The monitor shows the recordings and texts that are downloading, queued, shared or failed, with speed and peers. You can limit the speed and the number of books at once.
- Connections are always encrypted, trackers are asked over https only, and the program does not name itself. DHT is on only inside a VPN or when you switch it on; many public torrents cannot be found without it. The exception is a permanent link to a catalog: at every check the server asks the DHT which version is the newest, and never about books.
- Choose a VPN interface, and sharing uses nothing else. If the VPN goes down, sharing stops. A SOCKS5 proxy is supported too.

An observer without a VPN still sees that your server talks to many addresses.

### Updates and removal

- The module checks for new versions every hour and updates itself when nobody is listening. This can be switched off.
- After an Audiobookshelf update, the matching build is installed. Until there is one, the server runs with its stock web client.
- Builds are signed. One that does not start is rolled back.
- The side menu shows the version of the module and whether it is ready for a new Audiobookshelf.
- The library or the whole module can be deleted from the settings page. The books stay unless you ask to delete them too.

![Settings](docs/settings-en.jpg)

## Requirements

- Audiobookshelf in **Docker** (amd64 or arm64) or installed from the **deb package** (Debian, Ubuntu) with systemd.
- A version of Audiobookshelf that has a build: see the notes of the [latest release](../../releases/latest).
- For the package: Python 3.9 or newer. 500 MB of free disk space and 200 MB of free memory for the installation, plus space for the books.

## Installation

### Docker

Our image is the official Audiobookshelf with the module running beside it. Change the `image` line in your `compose.yml` and open the port for sharing:

```yaml
    image: ghcr.io/stiamon77/audiobookshelf-freelibrary:latest
    ports:
      - 13378:80
      - 45890:45890
```

```sh
docker compose up -d
```

Folders, users and books stay where they are. The first start makes a copy of the database in `config/free-library/backup`. A whole example is in [`docker/compose.yml`](docker/compose.yml).

- Choose the folder for the books inside a connected one, for example `/audiobooks/free-library`. The module refuses a folder that would go away together with the container.
- The port for sharing has to be the same on both sides and in the settings of the module.
- The module lies in `config/free-library` and updates itself. `docker compose pull` is needed only for a new Audiobookshelf.
- A VPN of the host is not visible inside the container. Run the VPN in a container of its own and join its network: `network_mode: service:vpn`.
- You can go back at any time: delete the module in its settings and put the former `image` line back.

### deb package

On the server:

```sh
curl -fsSLO https://github.com/stiamon77/audiobookshelf-freelibrary-mod/releases/latest/download/install.sh
sudo bash install.sh
```

From Windows over SSH, with the files of the [`windows`](windows) folder:

```bat
install.cmd root@server
```

Audiobookshelf restarts. The installer first makes a copy of its database in `/var/backups/abs-free-library`.

### Then

Open **Settings → Free Library** and follow the steps. On the second one give your catalog: a link or a file.

## Commands

In Docker write `docker exec <container>` in place of `sudo`. After `uninstall` the container works as plain Audiobookshelf; the command `install` switches the module on again.

| Command | What it does |
|---|---|
| `sudo abs-free-library status` | shows what is installed |
| `sudo abs-free-library update` | updates now |
| `sudo abs-free-library uninstall` | removes the module; the library, books and settings stay |
| `sudo abs-free-library uninstall --purge` | the same, and forgets the settings |
| `sudo abs-free-library uninstall --everything` | removes also the library, the downloaded books and the settings |
| `sudo abs-free-library export` | prints SQL with the files and magnet links of shared books, for the keeper of a catalog |

After the removal hidden books are visible again, and the API key made by the module is deleted.

## What works in the browser and in the phone app

The official phone app asks Audiobookshelf directly, so it does not get the new pages. A separate Android app does, **Free Library for Audiobookshelf**: the official app with our changes from `mobile/`. [Download it here](#android-app). It updates itself, or with "Check for an update" in its settings. The settings of the module stay in the browser.

| | Browser | Free Library for Android | Official phone app |
|---|---|---|---|
| Library, cards, listening, download when you press Play | yes | yes | yes |
| New, recommended and similar books | yes | yes | not shown |
| Want to listen | yes | yes, with a message in the morning | an ordinary playlist to play and change |
| Choosing books by several conditions | yes | yes | no |
| Stop lists | yes | your own; the common one in the browser | hides books; edit in the browser |
| Ratings | yes | yes | shown in the description |
| One card for a book | yes | yes; Android Auto shows every recording | every recording has a card |
| Series inside series | yes | yes | a flat list |
| Download to the server and its progress | yes | on the page of a book | no |
| Removing files from the server | yes | no | no |

## How it works

- `server/` is a small service on 127.0.0.1:13379. It runs as the `audiobookshelf` user, talks to the server through its API and never opens `absdatabase.sqlite`. The server takes the portraits of authors from it: for this one address the page of the module makes an exception in the protection of Audiobookshelf against requests to its own machine. Its own data is in `/var/lib/abs-free-library`.
- `client/` holds the pages. Audiobookshelf has no plugins, so they are built into a copy of the official web client of exactly the same release. The stock client stays in place.
- `mobile/` holds the changes that turn the official app into Free Library for Audiobookshelf, and its check on a virtual phone.
- `system/` holds the systemd units and the updater.
- `docker/` holds the image and its check: replacing the official image, updates, going back, removal.
- A stop list is a tag on the hidden books which the listener is not allowed to see. If the owner of the API key hides something, the module creates a service user `free-library`, so that it still sees all books itself.

## The catalog

You make a catalog yourself, of what you like, and share it by a link or as a file.

**Where to begin.** The structure, with all the tables and one book as an example, is in [`catalog/schema.sql`](catalog/schema.sql):

```bash
sqlite3 catalog.sqlite < schema.sql
```

The same is ready as an empty file: [`catalog/empty.sqlite`](catalog/empty.sqlite), to be opened with a program such as DB Browser for SQLite.

Fill the tables and load the file on the second step of the setup. Books, people, editions and magnet links are needed; series, genres, ratings and covers are optional. Traits of books (`traits`, `book_traits`) and similar books (`book_similars`) are optional too: with them the recommendations are more exact.

**The file**

- SQLite, optionally gzipped; a `.tar` archive with covers: `manifest.json` (the checksum of the catalog), `db/catalog.sqlite.gz`, `covers/…`; or a folder with the catalog [in parts](#a-big-catalog).
- The `meta` table must have `format` = 1, `source_id` and `version`.
- Never change ids after publishing: ratings, stop lists and downloaded files are tied to them.

**Recordings and texts**

- They are editions (`editions`) with `format_type` = `audio` or `text`. A recording gets the text in its own language.
- The link is a magnet in `book_resources.out_api`. The module does not use ordinary links to sites.
- The size comes from `files`, the number of pages from `page_count`.

**Covers.** The path is in `cover_path` of the book or the edition. A cover chosen by hand is not changed.

**Authors.** The portrait and the description come from `people.bio` and `people.portrait` of those who stand in `book_people` with `role_id` = 1. The portrait is a path like those of the covers, `covers/15/p1015.jpg` for example, and lies together with them; `entity_images` with `entity_type` = `person` works too. In descriptions paragraphs, `[b]`, `[i]`, `[h3]` and `[*]` are understood, other forum marks are dropped.

**The link to the catalog** may be an ordinary one or a permanent one: `magnet:?xs=urn:btpk:<public key>&s=<name>` ([BEP 46](https://www.bittorrent.org/beps/bep_0046.html)). A signed record in the DHT holds the hash of a torrent with one `.tar` file or a folder of parts. `manifest.sig` inside is signed with the same Ed25519 key.

### A big catalog

Covers take most of the space and seldom change. So a big catalog is better given not as one archive but as a folder:

```
manifest.json
db_8c72f89a35fe.sqlite.gz
covers_00000_acbeef149c5a.tar
covers_00001_797c2ba93a27.tar
```

- `manifest.json`: `{"format": "2", "kind": "full", "version": "…", "files": [{"path": "…", "size": …, "sha256": "…"}, …]}`. It lists every part; exactly one of them is the database.
- After the last `_` of a name stands the fingerprint of the part: when the content changes, so does the name. Parts with a known name are not downloaded again.
- `covers_*.tar` are plain tar files without compression, with the same paths as in `cover_path`. A thousand covers in each is handy: a new cover then changes one part.
- The link leads to `manifest.json`, the parts lie next to it. The site should be able to send a file from the middle (`Range`), or a broken part starts over.

**Three ways to connect it:** a link; files from the setup page (choose all at once); a path to a folder or a file that is already on the server. For tens of gigabytes the last one is the fastest: nothing goes through the browser and there is no second copy.

**Where the catalog lies.** In the folder for books, in `.db`: the system disk, above all of a container, is usually small. Downloads go there too. The packed database is deleted once it is unpacked; only the parts with covers stay, and pictures are read right from them. By them the module knows what to download of a new version, and takes covers for books you add later. A catalog that came by a permanent link is also shared further. Audiobookshelf does not see `.db`.

**Space and memory.** The folder for books needs as much as the catalog weighs. The system disk holds only the unpacked SQLite without pictures, about 1–5 KB a book. The service takes about 250 MB of memory for 50 thousand books and about 1 GB for 200 thousand.

**Cards.** A book that is not downloaded needs a stand-in, about 0.05 MB for an hour of sound: ten thousand books of ten hours are 5 GB. Stand-ins of versions before 0.19 were eleven times bigger, the module writes them anew by itself. Audiobookshelf takes in about 15 books a second. With a big catalog choose genres and authors, not everything at once.

[`ci/make_catalog.py`](ci/make_catalog.py) makes the smallest working example.

## Development

- **Translations:** `client/locales/*.json` (pages) and `server/locales/*.json` (texts written into books). The language follows Audiobookshelf. English and Russian are ready; anything missing falls back to English.
- **Releases** are built by [GitHub Actions](.github/workflows/release.yml). Every 6 hours it looks for a new Audiobookshelf, builds the client, installs the official package and the module on a clean machine and walks through the setup ([`ci/check.py`](ci/check.py)). Only what passes is signed and published; otherwise an issue is opened.
- **A new version:** change `VERSION` and describe it in `NOTES.json`.

## License

[GPL-3.0](LICENSE), like Audiobookshelf.
