-- The structure of a catalog for Free Library, a module for Audiobookshelf. SQLite.
-- There are no books here: fill it with what you like.
--
--   sqlite3 catalog.sqlite < schema.sql
--
-- The same as a ready file, for a program such as DB Browser for SQLite: empty.sqlite
--
-- Then load the file in Settings -> Free Library, or give a link to it. It may be gzipped (.sqlite.gz), or stand in a .tar
-- with covers; README.md tells how. Ids must not change once a catalog is published: ratings, stop lists and downloaded files hold on to them.
-- A working example with two invented books is made by ci/make_catalog.py.

-- ---------- what the module reads ----------

-- format is 1; source_id is the name of the catalog for programs, it never changes; version grows with every release
create table meta (key text primary key, value text);

-- A work. One row for all its recordings and texts
create table books (
  id integer primary key,
  is_collection integer,
  book_type_id integer,
  title text,
  subtitle text,
  title_orige text,
  first_publish_year integer,
  age_limit text,
  description text,
  original_language integer,
  cover_path text, -- covers/… inside the archive
  rating_avg real,
  updated_at text
);

-- Languages: code is what sets them apart, such as EN or RU
create table langs (
  id integer primary key,
  name text,
  code text
);

-- What can be listened to or read: format_type is 'audio' or 'text'
create table editions (
  id integer primary key,
  book_id integer,
  format_type text, -- audio, text
  publish_year integer,
  publisher_id integer,
  isbn text,
  page_count integer,
  duration_seconds integer, -- of the whole recording
  bitrate_kbps integer,
  cover_path text, -- the same, for one recording
  lang_id integer,
  rating_avg real,
  updated_at text
);

-- Authors, narrators, translators. The role stands in the links below
create table people (
  id integer primary key,
  last_name text,
  first_name text,
  last_name_orig text,
  first_name_orig text,
  pseudonyms text,
  sex text,
  birthday text,
  deathday text,
  country_id integer,
  bio text, -- shown for authors
  portrait text, -- covers/… inside the archive, for authors
  rating_common real,
  updated_at text
);

-- Who wrote the book: role_id 1 author, 2 co-author or compiler
create table book_people (
  id integer primary key,
  book_id integer,
  person_id integer,
  role_id integer
);

-- Who read the recording: role_id 3 narrator, 4 translator
create table edition_people (
  id integer primary key,
  edition_id integer,
  person_id integer,
  role_id integer
);

-- Series
create table series (
  id integer primary key,
  name text,
  fantlab_id integer,
  rating_avg real,
  image_path text,
  updated_at text
);

-- What is in a series: a book or another series. sort_order is the order of reading, series_number the number that is shown
create table series_items (
  id integer primary key,
  series_id integer,
  book_id integer,
  child_series_id integer,
  sort_order real,
  series_number real
);

-- A tree of genres: parent_id, empty for the upper ones
create table genres (
  id integer primary key,
  parent_id integer,
  name text,
  fantlab_id integer,
  path text
);

-- Genres of a book, the narrowest one is enough
create table book_genres (
  id integer primary key,
  book_id integer,
  genre_id integer
);

-- Labels, they become tags of a recording
create table labels (
  id integer primary key,
  name text
);

-- What has the label: entity_type 'edition'
create table entity_labels (
  id integer primary key,
  label_id integer,
  entity_type text,
  entity_id integer
);

-- Ratings from sites, from 0 to 10: entity_type 'book', roles_id 0, source is the name of the site
create table ratings (
  id integer primary key,
  entity_type text,
  entity_id integer,
  roles_id integer,
  rating real,
  votes_count integer,
  source text,
  updated_at text
);

-- Where the files are. source_name 'magnet', external_id the info hash, out_api the whole magnet link. 'magnet_internal' is a link of your own, it goes first. part_no for a recording in several torrents
create table book_resources (
  id integer primary key,
  edition_id integer,
  raw_title text,
  source_name text,
  external_id text,
  external_type text,
  item_no integer,
  part_no integer,
  bitrate_kbps integer,
  duration_seconds integer,
  is_collection integer,
  out_api text,
  out_api_essence text,
  is_downloaded integer,
  updated_at text
);

-- Files of an edition in their order: a recording by chapters, for a text the file of the book
create table files (
  id integer primary key,
  edition_id integer,
  file_path text,
  sort_order real,
  title text,
  duration_seconds integer,
  file_size_bytes integer,
  extension text,
  mime_type text,
  updated_at text
);

-- The numbers are fixed
create table roles (
  id integer primary key,
  name text
);

-- ---------- the rest: may stay empty or be left out ----------

-- What a collection consists of, both are books
create table collection_items (
  id integer primary key,
  parent_id integer,
  child_id integer,
  sort_order real
);

-- Pictures: file_path inside the archive, sha256 of the file
create table images (
  id integer primary key,
  file_path text,
  source text,
  width integer,
  height integer,
  size_bytes integer,
  mime_type text,
  sha256 text
);

-- Whose picture it is: entity_type book, edition or person (an author)
create table entity_images (
  id integer primary key,
  image_id integer,
  entity_type text,
  entity_id integer,
  sort_order integer
);

-- People on sites
create table people_resources (
  id integer primary key,
  people_id integer,
  source_name text,
  external_id text,
  role_type text
);

-- Countries
create table country (
  id integer primary key,
  name text,
  code text
);

-- Publishers
create table publishers (
  id integer primary key,
  name text
);

-- Kinds of works
create table book_types (
  id integer primary key,
  name text,
  fantlab_id integer,
  fantlab_key text,
  is_collection integer,
  is_cycle integer
);

-- What a book is like, for “You may like” and similar books. kind: 'mood', 'plot' (what happens), 'place', 'time', 'age' (for whom)
create table traits (
  id integer primary key,
  kind text,
  parent_id integer,
  name text,
  fantlab_id integer
);

-- Which traits the book has; share from 0 to 1 is how much it fits, empty means 1
create table book_traits (
  id integer primary key,
  book_id integer,
  trait_id integer,
  share real,
  source text
);

-- Books that readers name as similar. sort_order: 1 is the most similar one. One row is enough for both books
create table book_similars (
  id integer primary key,
  book_id integer,
  similar_book_id integer,
  sort_order integer,
  source text
);

-- Torrents with texts
create table torrents (
  id integer primary key,
  info_hash text,
  source_name text,
  external_id text,
  title text,
  content_type text,
  size_bytes integer,
  files_count integer,
  released_at text
);

-- Files of a torrent, file_index is the number for so=
create table torrent_files (
  id integer primary key,
  torrent_id integer,
  file_index integer,
  file_path text,
  archive_name text,
  kind text,
  size_bytes integer
);

-- An edition and its file in a torrent
create table edition_torrent_files (
  id integer primary key,
  edition_id integer,
  torrent_file_id integer,
  inner_name text,
  inner_size integer,
  sort_order integer
);

-- ---------- indexes ----------
create index editions_book_id on editions (book_id);
create index book_people_book_id on book_people (book_id);
create index book_people_person_id on book_people (person_id);
create index edition_people_edition_id on edition_people (edition_id);
create index edition_people_person_id on edition_people (person_id);
create index series_items_series_id on series_items (series_id);
create index series_items_book_id on series_items (book_id);
create index series_items_child_series_id on series_items (child_series_id);
create index book_resources_edition_id on book_resources (edition_id);
create index book_genres_book_id on book_genres (book_id);
create index files_edition_id on files (edition_id);
create index entity_images_entity_type_entity_id on entity_images (entity_type,entity_id);
create index ratings_entity_type_entity_id on ratings (entity_type,entity_id);
create index entity_labels_entity_type_entity_id on entity_labels (entity_type,entity_id);
create index book_genres_genre_id on book_genres (genre_id);
create index collection_items_parent_id on collection_items (parent_id);
create index edition_torrent_files_edition_id on edition_torrent_files (edition_id);
create index torrent_files_torrent_id_archive_name on torrent_files (torrent_id,archive_name);
create index book_traits_book_id on book_traits (book_id);
create index book_similars_book_id on book_similars (book_id);

-- ---------- what has to be there ----------
insert into meta values ('format', '1'), ('source_id', 'my-catalog'), ('version', '1'), ('name', 'My catalog');
insert into roles values (1, 'author'), (2, 'co-author'), (3, 'narrator'), (4, 'translator');
insert into langs values (1, 'English', 'EN'), (2, 'Русский', 'RU');

/* One book as an example:

insert into books (id, title, first_publish_year, description) values (1, 'Title', 1900, 'What it is about');
insert into people (id, first_name, last_name) values (1, 'Ann', 'Author'), (2, 'Ned', 'Narrator');
insert into book_people (book_id, person_id, role_id) values (1, 1, 1);
insert into genres (id, name) values (1, 'Adventure');
insert into book_genres (book_id, genre_id) values (1, 1);
insert into editions (id, book_id, format_type, duration_seconds, lang_id) values (1, 1, 'audio', 3600, 1);
insert into edition_people (edition_id, person_id, role_id) values (1, 2, 3);
insert into traits (id, kind, name) values (1, 'mood', 'Merry');
insert into book_traits (book_id, trait_id, share) values (1, 1, 1);
insert into book_resources (edition_id, source_name, external_id, out_api) values (1, 'magnet', '<info hash>', 'magnet:?xt=urn:btih:<info hash>');
insert into files (edition_id, file_path, sort_order, title, duration_seconds, file_size_bytes) values (1, '01.mp3', 1, 'Chapter 1', 3600, 50000000);

*/
