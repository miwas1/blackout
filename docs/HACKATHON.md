# QNX Global Hackathon: what the official pages say

Official rules checked on 11 December 2026. Earlier organizer notes were reviewed on 10 December.
Use the submission draft for the Devpost fields and the status table below for final checks.
[Submission draft](SUBMISSION.md) · [Devpost updates](https://qnx.devpost.com/updates)

| Page | URL | Copy dated |
| --- | --- | --- |
| Overview | https://qnx.devpost.com/ | 10 Dec 2026 |
| Rules | https://qnx.devpost.com/rules | 11 Dec 2026 |
| Resources | https://qnx.devpost.com/resources | 10 Dec 2026 |
| QNX Development License Agreement (Non-Commercial) v7 | https://www.qnx.com/download/feature.html?programid=51624 | 10 Dec 2026 |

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

New projects must be created during the submission period. Existing projects qualify with
a significant update during that period and an explanation of the work. Blackout's first
local commit is dated 9 December 2026. Third-party components remain subject to their
licences. The port-specific repository and upstream linking fields apply to entries in
Open-Source Contribution & Ports.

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
7. English submission materials. For a team entry, confirm all teammates accepted their
   invitations and the submitting representative has authority to enter for the team.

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

## Where the submission stands

The rules were rechecked on 11 December 2026.

| Requirement | Status |
| --- | --- |
| Public code and detectable licence | The unauthenticated GitHub API returned a public, non-fork repository and recognized Apache-2.0. Publish the current revision before submission. [GitHub repository](https://github.com/miwas1/blackout) |
| QNX 8.0 build and run instructions | The quick start lists QNX SDP, the x86_64 QEMU target, and the `qcc` toolchain. [README](../README.md#quick-start) |
| Working QNX evidence | QNX builds, fresh guest boots, live cuts, and application checks have reproducible commands and a file-by-file evidence map. [Validation](VALIDATION.md) · [QNX usage](QNX_USAGE.md) |
| English project description | Prepared in the submission draft with links to the QNX-specific mechanisms and output. [Submission draft](SUBMISSION.md) |
| Demo video under three minutes | The new local English demo runs 2:49. Upload it to YouTube with **Public** visibility, verify playback while signed out and enter the URL in Devpost. |
| Category and team | Select Developer Tooling & Host Tools on Devpost. Check accepted invitations and representation in Manage Team if entering as a team. |

A project can win one overall prize, one bonus and one community choice prize.

- **Best use of QNX-specific Technologies** needs no separate entry. What we would point to:
  the Power-Safe snapshot model, the snapshot hold devctl (tracked by the interposer and used
  as a fix in the second demo), and `LD_PRELOAD` interposition on a QNX process.
- **Best Codelab / Tutorial** needs a public tutorial URL on the form. The QNX 8.0
  snapshot-hold codelab is ready to publish with this revision. [Codelab](CODELAB.md)

## Open question for the owner

Phase 1 recorded how the filesystem behaved on our guest (which calls complete a snapshot,
what a cut leaves). Publishing that raw output could be read as a functional evaluation under
clause 4.6(i). So `NOTES/gates.md` is kept out of git, and the public documents cite the QNX
documentation for filesystem behaviour and report only findings about the programs under test.

The owner's plan cites an organiser answer on the hackathon forum about publishing
measurements (topic 45882) and reads it as allowing results about an entrant's own software.
That page refused our fetch, so it has not been read here. If it says that, it supports the
approach above.
