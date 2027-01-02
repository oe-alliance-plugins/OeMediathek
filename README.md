

# <p align="center">OeMediathek Plugin for Enigma2 (E²)</p>

<p align="center">
  <a href="https://github.com/oe-alliance-plugins/OeMediathek"><img alt="Repository size" src="https://img.shields.io/github/repo-size/oe-alliance-plugins/OeMediathek.svg"></a>
  <a href="https://visitorbadge.io/status?path=https://github.com/oe-alliance-plugins/OeMediathek"><img alt="Views" src="https://api.visitorbadge.io/api/visitors?path=https://github.com/oe-alliance-plugins/OeMediathek&label=Views&countColor=blue&style=flat"></a>
  <a href="https://visitorbadge.io/status?path=https://github.com/oe-alliance-plugins/OeMediathek"><img alt="Visitors today" src="https://api.visitorbadge.io/api/daily?path=https://github.com/oe-alliance-plugins/OeMediathek&label=Visitors%20Today&countColor=blue&style=flat"></a>
</p>

---

### 📦 Overview

Access to the media libraries of the German, Austrian and Swiss public broadcasters (German)

**Key features**
- **Channels:** own view for ARD, ZDF, Arte, 3sat, NDR, WDR, BR, MDR, HR, SWR, rbb, SR, ZDFinfo, ZDFneo, KiKA, Phoenix, Radio Bremen, funk, ARD alpha, ONE, tagesschau24, DW, ORF and SRF
- **Categories:** movies, series and documentaries of all channels
- **Filter:** audio description, sign language, trailers and language of the programs (MENU in the lists)
- **Search:** finds programs of all channels, also the running or a coming program from the EPG
- **Live** offers 20 channel groups and live events. Switch streams with CH+/-.
- **ZDF UHD** lists shows by their newest episode. Press GREEN to switch between date and A–Z.
- **TMDb** adds a show or movie search to MENU when the OpenATV TMDb plugin is installed. MENU still offers filters in show lists and bulk downloads in episode lists. In ZDF UHD, MENU opens TMDb directly.
- **Favorites:** for programs and single episodes, with watched marks
- **Lists:** picture of the selected program, optional MiniTV
- **Last played:** the last 100 programs
- **Resume:** optional, continues a program at the last position
- **Download:** queue in the background, up to three at the same time, optional with subtitles, picture, `.meta` and `.txt`
- **LCD4linux:** the picture of the selected or running program is available as `/tmp/cover/bild.jpg`, the channel logo for live streams

Package: `enigma2-plugin-extensions-oemediathek`

---

<div align="center">
<table>
  <tr>
    <td><b>🏗️ Build</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/buildbot.yml"><img alt="Build" src="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/buildbot.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/compile.yml"><img alt="Compile" src="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/compile.yml/badge.svg"></a>
      <br>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/pylint.yml"><img alt="Lint" src="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/pylint.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/ruff.yml"><img alt="Ruff" src="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/ruff.yml/badge.svg"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/autotag.yml"><img alt="Autotag" src="https://github.com/oe-alliance-plugins/OeMediathek/actions/workflows/autotag.yml/badge.svg"></a>
    </td>
  </tr>
  <tr>
    <td><b>🔍 Code quality</b></td>
    <td>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Quality Gate" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=alert_status"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Reliability" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=reliability_rating"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Security" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=security_rating"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Maintainability" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=sqale_rating"></a>
      <br>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Bugs" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=bugs"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Vulnerabilities" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=vulnerabilities"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Code smells" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=code_smells"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Duplicated lines" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=duplicated_lines_density"></a>
      <a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="Lines of code" src="https://sonarcloud.io/api/project_badges/measure?project=oe-alliance-plugins_OeMediathek&metric=ncloc"></a>
    </td>
  </tr>
  <tr>
    <td><b>📦 Releases</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/tags"><img alt="Latest version" src="https://img.shields.io/github/v/tag/oe-alliance-plugins/OeMediathek?label=Latest%20version&color=darkviolet"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/releases/latest"><img alt="Release date" src="https://img.shields.io/github/release-date/oe-alliance-plugins/OeMediathek?label=From&color=darkviolet"></a>
    </td>
  </tr>
  <tr>
    <td><b>📈 Activity</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/commits"><img alt="Last commit" src="https://img.shields.io/github/last-commit/oe-alliance-plugins/OeMediathek"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/commits"><img alt="Commits per year" src="https://img.shields.io/github/commit-activity/y/oe-alliance-plugins/OeMediathek.svg?label=commits%2Fyear"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/commits"><img alt="Commits per month" src="https://img.shields.io/github/commit-activity/m/oe-alliance-plugins/OeMediathek.svg?label=commits%2Fmonth"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/graphs/contributors"><img alt="Contributors" src="https://img.shields.io/github/contributors/oe-alliance-plugins/OeMediathek?style=flat"></a>
    </td>
  </tr>
  <tr>
    <td><b>🤝 Community</b></td>
    <td>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/stargazers"><img alt="Stars" src="https://img.shields.io/github/stars/oe-alliance-plugins/OeMediathek?style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/forks"><img alt="Forks" src="https://img.shields.io/github/forks/oe-alliance-plugins/OeMediathek?style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/issues"><img alt="Issues" src="https://img.shields.io/github/issues/oe-alliance-plugins/OeMediathek?color=blue&style=flat"></a>
      <a href="https://github.com/oe-alliance-plugins/OeMediathek/pulls"><img alt="Pull requests welcome" src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat"></a>
    </td>
  </tr>
  <tr>
    <td><b>🧾 Project</b></td>
    <td>
      <a href="LICENSE.txt"><img alt="License GPLv3" src="https://img.shields.io/badge/License-GPLv3-blue.svg"></a>
      <img alt="Platform Enigma2" src="https://img.shields.io/badge/Platform-Enigma2-orange.svg">
      <a href="https://python.org"><img alt="Python 3" src="https://img.shields.io/badge/Python-3.x-darkviolet.svg?style=flat"></a>
    </td>
  </tr>
</table>
<a href="https://sonarcloud.io/summary/new_code?id=oe-alliance-plugins_OeMediathek"><img alt="SonarQube Cloud" src="https://sonarcloud.io/images/project_badges/sonarcloud-light.svg"></a>
</div>

---

### 📜 License Information [![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)

This is free software; you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation

This plugin is released under GPLv3. See [LICENSE](https://www.gnu.org/licenses/gpl-3.0.html#license-text) for full details.

<img width="120" height="58" alt="GPLv3_Logo svg" src="https://github.com/user-attachments/assets/67d32b0a-2a44-4fa9-a972-202daf28808e" />

---

### 🙏 Credits

**🧑‍💻 Author**
- Original idea and created by [**boingbasti**](https://github.com/boingbasti/e2-oe-mediathek)

**Special thanks**
- All contributors and testers
- Open source community
- Enigma2 developers

---

### 🤝 Contributing & Contact

OeMediathek is created by users for users and we welcome every contribution. There are no highly paid developers. There are only users who have seen a problem and done their best to fix it. This means OeMediathek will always need the contributions of users like you. How can you get involved?

For questions or feedback, feel free and please open an issue or contribute with a Pull Request!

Pull requests are very welcome for:
- **Coding:** Developers can help by fixing a bug, adding new features, Integration improvements, Feature enhancements
- **Localization:** Translate into your native language.
- **Helping users:** Our support process relies on enthusiastic contributors like you to help others.

Your contribution is very welcome! Follow these steps:

1. 🍴 Fork this repository
2. 🔄 Create a branch for your feature
3. 💻 Make your changes
4. ✅ Commit using conventional messages
5. 📤 Push to your branch
6. 🔍 Open a Pull Request

Enjoy and help us improve it today. :)

### 🚨 Disclaimer

The project author is not responsible for how this software is used by others. It is not intended to be used for accessing or distributing copyrighted materials without authorization.
Users are solely responsible for determining the legality of their actions.

This repository has no control over the streams, links, or the legality of the content provided by the different hosts (including all mirror sites). It is the end user's responsibility to ensure the legal use of these streams, and we strongly recommend verifying that the content complies with all applicable laws, including copyright laws and regulations of your country's jurisdiction before use.

---

### 🤝 Contributing Details

For detailed contributing guidelines including testing procedures and AI policy, please see [CONTRIBUTING.md](https://github.com/oe-alliance-plugins/.github/blob/main/docs/CONTRIBUTING.md).

---

⭐️ If you find this plugin useful, please give it a star on GitHub!
Thanks! ❤️ 💞 💖 ❤️‍🔥 💗
