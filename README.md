# Free Library for Audiobookshelf / Свободная библиотека для Audiobookshelf

[English](#english) · [Русский](#русский)

## English

Adds a **Free Library** section to the Audiobookshelf settings. You connect a catalog of freely available audiobooks, choose genres, subgenres, authors and books, and get a library with cards. The audio is downloaded when you want it: all at once, or when you press Play.

Requirements: Audiobookshelf installed from the deb package (systemd), the version listed in `manifest.json`; Python 3.9+. Docker is not supported yet.

    curl -fsSLO https://github.com/stiamon77/audiobookshelf-freelibrary-mod/releases/latest/download/install.sh
    sudo bash install.sh                   # install or repair
    sudo abs-free-library status           # what is installed
    sudo abs-free-library update           # update now
    sudo abs-free-library uninstall        # remove; the library and books stay
    sudo abs-free-library uninstall --everything   # delete also the library, the downloaded books and the settings

From Windows over SSH: `windows/install.cmd root@server`.

How it works:

- `server/` is a small service on 127.0.0.1:13379. It runs as the `audiobookshelf` user, talks to the server through its API and never opens `absdatabase.sqlite`.
- `client/` is the settings page. Audiobookshelf has no plugins, so the page is built into a copy of the official web client of exactly the same release. The stock client stays in place: if the versions do not match, the server starts with it.
- `system/` holds the systemd units and the updater. It checks for a new build every 6 hours, after every Audiobookshelf update and when you press the button. Builds are signed; a build that does not start is rolled back.
- Books taken by a magnet link get names like 001.mp3 on the disk and are shared further under the same hash; other files of the torrent are left out.
- A book without audio is a file of the right length that says in a voice (Russian or English, as Audiobookshelf is set) that the book is on its way, so Audiobookshelf shows it and keeps the listening position when the real audio arrives.

Downloads and sharing: books come from peers (libtorrent) or from archive.org. A downloaded book is shared for as long as it stays on the disk. The page shows what is being downloaded, how much is left, who is connected, and has speed limits.

Ratings and stop lists: everyone rates a book and a recording on the book page; the server average goes into the description, so every app shows it. A stop list hides genres, authors, narrators and books from its owner; administrators also have a common list for all listeners. It works through Audiobookshelf's own permissions: hidden books carry a tag that the listener may not see, so it holds in the mobile app too. When the owner of the API key hides something, the module creates a service user `free-library` to keep seeing all books. Removing the module makes everything visible again and deletes the API key it created.

Several recordings of a book: on the shelves the book has one card, with the number of its recordings on the cover; point at the card to see them all. Which one stands on the shelf: the one the listener pinned; the one whose voice he rated best; the one he listened to last; the one the administrator pinned for everybody; then by ratings, language, downloaded files and the alphabet. This works in the web client; the mobile app shows every recording. It can be switched off in the settings.

Series inside series: Audiobookshelf keeps all series in one flat list. The module puts them back into each other as in the catalog: the shelf shows the outermost series with the number of the series inside, the page of a series shows them as a folding tree, and the book page shows the whole path. This works in the web client and can be switched off in the settings.

Privacy: connections are always encrypted, plain ones are refused; only TCP; trackers over https only; local discovery is off; DHT works only inside a VPN or when you switch it on; the program does not name itself. An observer can still see that the server talks to many addresses. Only a VPN hides that: choose its interface on the page and sharing never goes around it. If the VPN disconnects, sharing stops.

`sudo abs-free-library export` prints SQL with the files and magnet links of shared books for the keeper of the catalog.

Catalog: an SQLite file, optionally gzipped. The tables the module reads are listed in `server/catalog.py` (`NEEDED`). The `meta` table must have `format` = 1, `source_id` and `version`. Never change ids after publishing.

Translations: `client/locales/*.json` (page) and `server/locales/*.json` (texts written into books). The language follows Audiobookshelf; missing languages fall back to English.

Releases are built by GitHub (`.github/workflows/release.yml`): every 6 hours it looks for a new Audiobookshelf, builds the client, installs the official package and the module on a clean machine and walks through the whole setup (`ci/check.py`). Only if everything passes is the release signed and published. If Audiobookshelf changed too much, nothing is published and an issue is opened; servers keep running with the stock client. For a new module version change `VERSION` and add a line to `NOTES.json`.

License: GPL-3.0, like Audiobookshelf.

## Русский

Добавляет в настройки Audiobookshelf раздел **Free Library**. Вы подключаете базу свободных аудиокниг, выбираете жанры, поджанры, авторов и произведения и получаете библиотеку с карточками. Файлы книг скачиваются, когда нужно: сразу все или когда нажали «Слушать».

Нужно: Audiobookshelf из пакета deb (systemd) той версии, что указана в `manifest.json`; Python 3.9 или новее. Docker пока не поддерживается.

    curl -fsSLO https://github.com/stiamon77/audiobookshelf-freelibrary-mod/releases/latest/download/install.sh
    sudo bash install.sh                   # установить или починить
    sudo abs-free-library status           # что установлено
    sudo abs-free-library update           # обновить сейчас
    sudo abs-free-library uninstall        # удалить; библиотека и книги останутся
    sudo abs-free-library uninstall --everything   # удалить и библиотеку, и скачанные книги, и настройки

С Windows по SSH: `windows/install.cmd root@сервер`.

Как устроено:

- `server/` — небольшая служба на 127.0.0.1:13379. Работает от пользователя `audiobookshelf`, общается с сервером через его API и не открывает `absdatabase.sqlite`.
- `client/` — страница настроек. Плагинов в Audiobookshelf нет, поэтому страница встроена в копию официального веб-клиента той же версии. Штатный клиент остаётся на месте: если версии не совпали, сервер запускается с ним.
- `system/` — службы systemd и сторож обновлений. Он ищет новую сборку раз в 6 часов, после каждого обновления Audiobookshelf и по кнопке. Сборки подписаны; если новая не запустилась, возвращается прежняя.
- Пока файлы книги не скачаны, на их месте лежит файл нужной длины, который голосом (по-русски или по-английски, как настроен Audiobookshelf) просит подождать. Так Audiobookshelf показывает книгу и сохраняет место прослушивания, когда приходят настоящие файлы.

Скачивание и раздача: книги приходят от участников (libtorrent) или из archive.org. Скачанная книга раздаётся, пока лежит на диске. На странице видно, что качается, сколько осталось, кто подключён; там же пределы скорости.

Рейтинги и стоп-листы: на странице книги каждый ставит оценку книге и озвучке; средняя по серверу попадает в описание, поэтому видна в любом приложении. Стоп-лист скрывает жанры, авторов, чтецов и книги от своего хозяина; у администратора есть ещё общий, для всех слушателей. Работает через права самого Audiobookshelf: на скрытой книге стоит метка, которую слушателю видеть нельзя, поэтому действует и в мобильном приложении. Если что-то скрывает владелец ключа API, модуль создаёт служебного пользователя `free-library`, чтобы самому видеть все книги. После удаления модуля всё снова видно, созданный им ключ API удаляется.

Несколько озвучек у книги: на полках у книги одна карточка, на обложке число озвучек; наведите на карточку, и откроется список. На полке стоит та, что слушатель отметил булавкой; затем та, чей голос он оценил выше; та, которую слушал последней; та, что администратор отметил для всех; дальше решают оценки, язык, скачанные файлы и алфавит. Это работает в браузере; приложение на телефоне показывает все озвучки. В настройках можно выключить.

Серии внутри серий: Audiobookshelf держит все серии одним плоским списком. Модуль складывает их друг в друга, как в каталоге: на полке видны только внешние серии с числом подсерий, на странице серии подсерии идут сворачиваемым деревом, а на странице книги виден весь путь. Это работает в браузере, в настройках можно выключить.

Конфиденциальность: соединения только с шифрованием, незашифрованные отклоняются; только TCP; трекеры только по https; поиск в локальной сети выключен; DHT работает только внутри VPN или если включить его вручную; программа себя не называет. Со стороны всё равно видно, что сервер общается со многими адресами. Это скрывает только VPN: выберите его интерфейс на странице, и раздача не пойдёт в обход. Если VPN отключится, раздача остановится.

`sudo abs-free-library export` печатает SQL с файлами и magnet-ссылками раздаваемых книг — для того, кто ведёт базу.

База: файл SQLite, можно сжатый gzip. Какие таблицы читает модуль — `server/catalog.py` (`NEEDED`). В таблице `meta` обязательны `format` = 1, `source_id` и `version`. Номера после публикации не менять.

Переводы: `client/locales/*.json` (страница) и `server/locales/*.json` (тексты, которые пишутся в книги). Язык берётся из Audiobookshelf; если перевода нет, показывается английский.

Выпуски собирает GitHub (`.github/workflows/release.yml`): раз в 6 часов ищет новый Audiobookshelf, собирает клиент, ставит на чистую машину официальный пакет и модуль и проходит всю настройку (`ci/check.py`). Выпуск подписывается и публикуется, только если всё прошло. Если Audiobookshelf изменился слишком сильно, ничего не выходит и создаётся задача (issue); серверы работают со штатным клиентом. Для новой версии модуля поменяйте `VERSION` и добавьте строку в `NOTES.json`.

Лицензия: GPL-3.0, как у Audiobookshelf.
