# gfgLock on F-Droid

How gfgLock gets into F-Droid's catalog. The recipe is [`fdroid/io.github.shahfaisalgfg.gfglock.yml`](../fdroid/io.github.shahfaisalgfg.gfglock.yml), and the listing's text and pictures are in [`fastlane/metadata/android/en-US`](../../fastlane/metadata/android/en-US) at the top of the repository, where F-Droid looks for them.

[Back to the Android README](../README.md)

## Submitting it

1. Release first: F-Droid builds from a tag, `android-v0.1.0`, on the public repository.
2. Fork [fdroiddata](https://gitlab.com/fdroid/fdroiddata) on GitLab and add the recipe as `metadata/io.github.shahfaisalgfg.gfglock.yml`. Put the tag's full commit hash in every `commit:`; F-Droid asks for a hash, not a tag.
3. In the fork, run `fdroid lint io.github.shahfaisalgfg.gfglock` and `fdroid build io.github.shahfaisalgfg.gfglock`, or let GitLab's checks run them.
4. Open a merge request with the template "App inclusion". The reviewers' questions come there.

Later versions need no work: F-Droid finds the new `android-v` tag and builds it. Raise `versionCode` in `app/build.gradle.kts` with each release, and add its notes as `changelogs/<versionCode>.txt`.

F-Droid signs its copy with its own key, so a copy from F-Droid and one from GitHub or Google Play can't be installed over each other.

## What the reviewers look at

- **Network:** the app connects only when **Check for updates** is tapped, and asks GitHub which versions are out. It downloads nothing.
- **All files access:** the app encrypts files where they are, in any folder the user picks.
- **Native code:** Argon2's reference C code, built from source in `argon2/`.
- **Test files:** the encrypted files in `format/src/test/resources` and `tests/fixtures` are the scanner's only findings. They are test vectors, not programs.

## Checking the recipe

```sh
pip install fdroidserver
fdroid lint io.github.shahfaisalgfg.gfglock
```

The scanner (`fdroid scanner`) finds no problem in the source.
