# gfgLock on Google Play

What the Play Console asks for, with the answers, and the steps of the closed test. The listing's text and pictures are in [`fastlane/metadata/android/en-US`](../../fastlane/metadata/android/en-US); `python scripts/make_store_assets.py` draws the pictures again.

[Back to the Android README](../README.md)

## Order of work

1. Open a Play Console account at <https://play.google.com/console> and finish Google's identity check.
2. Create the app: name **gfgLock: file encryption**, language English (United States), an app, free.
3. Fill in **App content** and the **Main store listing** with the answers below.
4. **Testing > Closed testing**: create a track, upload `app-release.aab`, and add the testers by email list or Google Group.
5. Send the testers the opt-in link with [the guide for testers](#guide-for-testers).
6. Keep at least 12 testers opted in for 14 days in a row. One who leaves early doesn't count, so 15 is safer.
7. **Dashboard > Apply for production**. Google asks how the test went; [note the answers](#notes-for-the-production-application) while it runs.

The rule for new personal accounts: [App testing requirements](https://support.google.com/googleplay/android-developer/answer/14151465).

## The build

```powershell
.\gradlew.bat :app:bundleRelease
```

The bundle is `app/build/outputs/bundle/release/app-release.aab`, signed with the upload key (see [Building](../README.md#building)). Accept **Play App Signing**: Google then holds the key that signs what phones install. Every upload needs a higher `versionCode` in `app/build.gradle.kts`.

A copy from Google Play and one from GitHub are signed with different keys, so one can't be installed over the other. Files and vaults stay on the phone when gfgLock is uninstalled; its settings and fingerprint unlock don't.

## Store settings

| Field | Answer |
|---|---|
| Category | Tools |
| Email | shahfaisalgfg@gmail.com |
| Website | https://github.com/ShahFaisalGfG/gfgLock |
| Privacy policy | https://github.com/ShahFaisalGfG/gfgLock/blob/main/PRIVACY.md |

## App content

| Section | Answer |
|---|---|
| Ads | No ads |
| App access | All of the app is available without special access. A vault's password is made by the user in the app |
| Target audience | 18 and over |
| Content rating | Category: Utility. No to every question about content, and no sharing between users |
| Data safety | No data collected, no data shared. The app has no account and sends no user data |
| Government app, financial features, health | No |

### All files access

- **Use:** disk and folder encryption and locking.
- **Why it is needed:** "gfgLock's core purpose is to encrypt the user's files and folders. The user picks files or whole folders of any type, anywhere on the phone, an SD card, or a USB drive, and gfgLock writes the encrypted file beside the original, checks it, and removes the original. Its vaults are folders of encrypted files that the user can copy to a PC and open there."
- **Why other ways don't work:** "The Storage Access Framework asks for each folder, can't be used for the storage's root or the Download folder, and can't replace a file beside its original in folders the user reaches through the app's own browser. The MediaStore covers media only, while gfgLock encrypts files of any type."

Google's rule: [All files access](https://support.google.com/googleplay/android-developer/answer/10467955).

### Foreground services

Google asks for a description, what happens if the task is put off, and a link to a video for each type ([rule](https://support.google.com/googleplay/android-developer/answer/13392821)). An unlisted YouTube video or a shared Drive file works.

| Type | Description | If it is put off or cut short | What the video shows |
|---|---|---|---|
| `dataSync` | Encrypts, decrypts, or adds to a vault the files the user chose, with progress and Stop in a notification | The files stay unencrypted while the user believes they are protected | Choose files, tap Encrypt, leave the app, and see the notification's progress until it is done |
| `specialUse` | While a vault is unlocked, locks it after the time the user set and when the screen turns off, with Lock now in a notification | A vault would stay open longer than the user allowed | Unlock a vault, see the notification, turn the screen off and on, and find the vault locked |

"Block screenshots" in Settings must be off while the videos are recorded.

## Guide for testers

> Thank you for testing gfgLock, an app that encrypts files.
>
> 1. Open the link on your Android phone and tap **Become a tester**, then install gfgLock from Google Play.
> 2. **Please keep it installed for at least 14 days.** Google counts only people who stay.
> 3. Use it a few times in those days. Use copies of files, not your only ones:
>    - Encrypt a photo and a document, then decrypt them.
>    - Make a vault, save its recovery key, add a few files, lock it, and unlock it with your fingerprint.
>    - Open a video from the vault. Turn the screen off and check that the vault is locked.
> 4. Tell us what was confusing, slow, or broken: on the app's Google Play page under **Private feedback to developer**, or by email to shahfaisalgfg@gmail.com. Say which phone you have.
>
> Nobody can recover a forgotten password, so keep the recovery key.

## Notes for the production application

Keep these while the test runs:

- How the testers were found, and how easy that was.
- What they used, how often, and what they said.
- What changed because of it, with the version of each fix.
- Who gfgLock is for, and what it does better than others: the same files and vaults on the phone and the PC, open source, no account.
- How it was decided that the app is ready.
