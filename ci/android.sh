#!/bin/bash
# The newest Android app goes into the newest release of the module, under a name that never changes:
# people look there first, and .../releases/latest/download/free-library-android.apk always works.
# Runs after a release of the module and after a release of the app. Needs GH_TOKEN and GITHUB_REPOSITORY.
set -euo pipefail
app=$(gh api --paginate "repos/$GITHUB_REPOSITORY/git/matching-refs/tags/app-v" --jq '.[].ref' | sed 's#^refs/tags/##' | sort -V | tail -1)
[ -n "$app" ] || { echo 'There is no app yet'; exit 0; }
module=$(gh release view --repo "$GITHUB_REPOSITORY" --json tagName -q .tagName)
version=${app#app-v}; url="https://github.com/$GITHUB_REPOSITORY/releases"
work=$(mktemp -d); trap 'rm -r "$work"' EXIT
gh release download "$app" --repo "$GITHUB_REPOSITORY" --pattern '*.apk' --output "$work/free-library-android.apk"
gh release upload "$module" "$work/free-library-android.apk" --repo "$GITHUB_REPOSITORY" --clobber
{
  cat <<T
<!-- android -->
## Android app $version

**[Download free-library-android.apk]($url/latest/download/free-library-android.apk)** · [what is new]($url/tag/$app)

The official Audiobookshelf app with ratings, recordings, stop lists and downloads of this module. Later it updates itself.

**Приложение для Android $version**: [скачать free-library-android.apk]($url/latest/download/free-library-android.apk) · [что нового]($url/tag/$app). Официальное приложение Audiobookshelf с оценками, озвучками, стоп-листами и загрузкой этого модуля. Дальше обновляется само.

## Module for the server

\`install.sh\` installs the module and gets \`module-…\` and \`client-…\` (web pages, not the phone app) by itself. / \`install.sh\` ставит модуль и сам берёт \`module-…\` и \`client-…\` (страницы для браузера, не приложение).
<!-- /android -->

T
  gh release view "$module" --repo "$GITHUB_REPOSITORY" --json body -q .body | tr -d '\r' | sed '/<!-- android -->/,/<!-- \/android -->/d' | sed '/./,$!d'
} > "$work/body.md"
gh release edit "$module" --repo "$GITHUB_REPOSITORY" --notes-file "$work/body.md"
echo "The app $version is in $module"
