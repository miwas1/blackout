# QNX Global Hackathon: what the official pages say

Read on 9 Dec 2026 from the three Devpost pages and the documents they point to. Where a page
was served from a cache the copy date is given; the official rules can be amended by posting,
so re-read the live rules page before submitting.

| Page | URL | Copy dated |
| --- | --- | --- |
| Overview | https://qnx.devpost.com/ | 9 Dec 2026 |
| Rules | https://qnx.devpost.com/rules | 23 Nov 2026 |
| Resources | https://qnx.devpost.com/resources | 10 Nov 2026 |
| QNX Development License Agreement (Non-Commercial) v7 | http://www.qnx.com/download/feature.html?programid=51624 | 7 Dec 2026 (excerpts only, not the whole PDF) |

## Dates

- Submission period: 2 Nov 2026 11:00 ET to **15 Dec 2026 14:00 ET** (20:00 Lagos).
- Judging and public voting: 15 Jan to 29 Jan 2027. Winners on or around 4 Feb 2027.
- No changes to a submission after the deadline.

## What counts as a project

Either software that runs on QNX 8.0 on any supported target "including QEMU", or
"a host-based tool running on Windows, macOS, or Linux that builds, tests, analyzes, or
otherwise supports software targeting QNX 8.0". Blackout is the second kind.

Category 4, **Developer Tooling & Host Tools**: "tools that make building for QNX easier, on
the host or on the target."

The project must be newly created between 2 Nov and 15 Dec 2026. Third-party code must be
used within its licence, and the submission must build on it rather than repackage it.

## What must be submitted

1. A public repository on GitHub, GitLab or Bitbucket with all source, assets and instructions.
   It must carry an open-source licence file that the host detects and shows in the About
   section. It "must show that the project genuinely builds for or runs on QNX 8.0, not
   merely that QNX 8.0 is named in the README".
2. Build and run instructions "specifying the QNX version, the target (hardware or QEMU),
   and the toolchain used".
3. A text description of features and functionality.
4. A demo video: under three minutes, public on YouTube, showing the project working on the
   device it was built for, with no third-party trademarks or copyrighted music without
   permission. Judges need not watch past three minutes.
5. One category chosen on the form.
6. **Evidence of QNX use.** The description must "identify the relevant files, functions,
   output, or demonstration" so reviewers can verify the QNX connection. For host tools the
   rules accept "output or functionality specifically intended to build, analyze, test,
   deploy, debug, or manage software for QNX 8.0". `docs/QNX_USAGE.md` is our answer to this.

## Judging

Stage one is pass/fail: fits the theme and reasonably applies the required tools.
Stage two is four equally weighted criteria:

1. **Technological Implementation.** "How well is the project built, and how effectively does
   it use QNX 8.0? ... a working, non-trivial implementation that genuinely builds for or
   runs on QNX?"
2. **Design.** "a complete, coherent product experience not just a technical proof of concept".
3. **Potential Impact.** "a credible, specific case for solving a real problem in a market QNX
   serves or wants to serve, and ... why a real-time foundation like QNX is the right choice".
4. **Innovation & AI Creativity.** "a creative, non-obvious use of QNX" and "genuine
   understanding of the problem space". The text does not require AI.

"Judges are not required to test the Project and may choose to judge based solely on the text
description, images, and video." Ties break on the criteria in the order above.

The listed judges are QNX staff, including engineering leads. Claims about QNX behaviour will
be read by people who know it.

## Prizes relevant to us

- Grand Prize $10,000. Best of Developer Tooling & Host Tools $4,000, runner-up $2,000.
  Three honourable mentions at $1,000.
- Bonus, **Best use of QNX-specific Technologies**, $3,500: open to every eligible submission
  with no separate entry. Examples given: "native message passing, resource managers,
  microkernel architecture, startup and boot customization, real-time services, and security
  policies".
- Bonus, **Best Codelab / Tutorial**, $3,500: needs a separate URL on the form, a tutorial
  written during the submission period that teaches a task on or for QNX 8.0. It need not
  relate to the project.
- One project can win one overall prize, one bonus prize and Community Choice.

## Licence terms that constrain the repo

The rules say use of the tools "will be subject to the license agreement related thereto".
For QNX Everywhere that is the QNX Development License Agreement (Non-Commercial) v7.
Clauses seen in the excerpts:

- **4.6(i)**: the developer shall not "release, publish, and/or otherwise make available to
  any third party the results of any performance or functional evaluation of the Software
  without the prior written approval of BlackBerry". This is the source of the brief's rule
  that findings are about the program under test and never about QNX.
- **4.2.2**: distributing QNX runtime pieces is allowed only for limited demonstration and
  only under the end-user agreement in Exhibit B. So no QNX binaries, headers or images in
  the repo; the README says how to obtain them.
- **4.2.3**: a single-user licence installs on at most two developer systems.
- **4.2.6**: the Software may not be used in a cloud computing environment, apart from the
  IDE, build servers and other developer tools. So QNX guests run on the local machine only:
  no cloud CI job and no hosted notebook may boot a QNX image.
- **4.6(n)**: do not mix this licence with a commercial or partner licence in one installation.

Not found in the excerpts: wording about comparisons with other operating systems. The
brief's rule against such comparisons stands regardless, as the stricter position.

## Resources the organisers list

- QNX Everywhere (free licence): https://qnx.software/en/developers/get-started/qnx-everywhere
- SDP 8.0 Quick Start Guide: https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.quickstart/topic/about.html
- QNX Everywhere documentation: https://www.qnx.com/developers/docs/qnxeverywhere/index.html
- Full QNX 8.0 documentation: https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxsdp.nav/topic/bookset.html
- QNX Toolkit for VS Code: https://www.qnx.com/developers/docs/8.0/com.qnx.doc.qnxtoolkit.user_guide/topic/quickstart_guide.html
- Codelabs: https://qnx.github.io/codelabs/
- Sample projects: https://gitlab.com/qnx/projects and https://gitlab.com/qnx/sample-apps
- QNX on GitHub: https://github.com/qnx and https://github.com/qnx-ports
- Open-source ports dashboard: https://oss.qnx.com/
- Free training: https://learning.qnx.com/
- Support: QNX Discord, https://discord.gg/Jj4EkkrFTT ("the main support channel")

## What this means for Blackout

- The brief already matches the rules on deadline, criteria, licence and README contents.
- The README needs a specific impact case (who loses what when a meter forgets a recharge)
  and a plain statement of why this problem is specific to how QNX stores data.
- The submission text must point at files and functions. Keep `docs/QNX_USAGE.md` current as
  the engine is written, not at the end.
- The video shows real QNX booting in QEMU and the report. No music, no third-party logos.
- Open question for the owner: Phase 1 gate 2 records how the filesystem behaved on our
  guest. Publishing that raw output could be read as a functional evaluation under 4.6(i).
  Until decided, treat `NOTES/gates.md` as possibly private and let public documents cite
  the QNX documentation for filesystem behaviour.
