# Third-party notices

The application code is licensed under the [MIT License](LICENSE).
The bundled fonts retain their own SIL Open Font License 1.1 terms:

| Font | Copyright holder | Included license |
| --- | --- | --- |
| Lato Regular 2.015 | tyPoland Lukasz Dziedzic | [Lato-OFL.txt](mediadhob/fonts/Lato-OFL.txt) |
| Lateef SemiBold 4.400 | SIL Global | [Lateef-OFL.txt](mediadhob/fonts/Lateef-OFL.txt) |

Font sources: [Lato](https://www.latofonts.com/),
[Lateef](https://software.sil.org/lateef/). License references:
[Lato OFL](https://github.com/google/fonts/blob/main/ofl/lato/OFL.txt),
[Lateef OFL](https://github.com/google/fonts/blob/main/ofl/lateef/OFL.txt).
The included copyright notices also preserve the information embedded in
the actual bundled font files.

Python dependencies and FFmpeg are separate projects with their own licenses.
FFmpeg is not bundled with this package.

Dailymotion extraction uses yt-dlp and curl-cffi. Those projects retain their
own licenses. MediaDhob is not affiliated with Dailymotion.

## OpenCode terminal design

The bundled theme documents and resolved color tokens originate from
[anomalyco/opencode](https://github.com/anomalyco/opencode/tree/f7577a1f65b465b35b0dcb30b23f22c14e3b5460),
copyright (c) 2025 opencode, under the MIT License. The complete license is included
at [mediadhob/design/OPENCODE-LICENSE.txt](mediadhob/design/OPENCODE-LICENSE.txt).

The Textual interface adapts OpenCode's default terminal layout, dialog patterns,
semantic colors and glyph treatment to Python. The MEDIADHOB wordmark is app-owned;
the four-row split-tone treatment follows OpenCode. This is not an official
OpenCode product. See [the source map](mediadhob/design/SOURCE.md) for the pinned
references and the distinction between copied tokens and adapted components.
