# Blackout documentation site

This static site contains the developer guide and copies of the repository's public sample
reports and scenarios. Edit the guide in `public/index.html`. The build stages the published
files in `site/dist/`. The repository README points readers to the public guide and its
interactive meter comparison. The build also publishes the gateway examples, including the per-example JSON and JUnit output. Only use synthetic, reviewed data in these files. [Blackout Docs](https://blackout-docs.amplify.app/)

## Build and preview

From the repository root, use Node.js 22 or later to build the guide. Preview it with
Python's local HTTP server.

```sh
node site/build.mjs
python3 -m http.server 8080 --bind 127.0.0.1 --directory site/dist
```

Open `http://127.0.0.1:8080/`. Try the search box, copy a code block, and open the sample
comparison. You can also open `site/dist/index.html` from your file manager.

## Languages

The guide is published in English at `/`, French at `/fr/`, German at `/de/` and Japanese at
`/ja/`. English in `public/index.html` is the source. Each translation is a full copy in
`i18n/<code>.html` with the same markup, ids, links and code; only the readable text
differs. The build refuses a translation whose tags, ids, links, code blocks or `<kbd>` keys
differ from the English page, so update every translation when you change the English
markup or code. Release notes stay in English on every page.

The build injects the language switcher at `<!-- language-switch -->` and the canonical and
`hreflang` links at `<!-- alternates -->`. `public/lang.js` sends a first visit to the English
home page to the guide in the browser's preferred language and remembers a language picked
from the switcher; a page opened by its language URL is always shown as is. The interface
text that `public/app.js` writes, such as **Copy** and the search status, is in its `strings`
table. To add a language, add its translation, an entry in `languages` in `build.mjs`, its
code in `SUPPORTED` in `lang.js` and its `strings` in `app.js`.

## Release notes and developer feedback

Edit [CHANGELOG.md](../CHANGELOG.md) for user-facing changes. Put newer releases first,
using level-two version headings, level-three categories, and bullet lists. The site build
renders the changelog into the searchable release notes section. The next Amplify deployment
publishes those notes. [Hosted release notes](https://blackout-docs.amplify.app/#release-notes)

Track developer feedback in GitHub Issues. Triage each report with a label and an owner,
then link the fixing pull request with `Fixes #123` using the issue's number. GitHub can
close the issue when the PR merges into the default branch. For user-facing fixes, record
the change and link the issue in the relevant changelog entry.
[GitHub Issues](https://github.com/miwas1/blackout/issues) ·
[Linking pull requests to issues](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)

## Update the existing Amplify Gen 3 app

Use the AWS account and Region that own the `blackout-docs` app. Its `production`
environment serves the URL linked from the repository README.

### Deploy with the AWS CLI

From the repository root, check that `blackout-docs` appears in the app list before
deploying. Use a current AWS CLI v2 with the `amplifygen3` command. Select the owning
account and Region with `--profile` and `--region` if your CLI defaults differ.

```sh
node site/build.mjs
aws amplifygen3 app list
aws amplifygen3 env get --app blackout-docs --env production
aws amplifygen3 deploy --app blackout-docs --env preview --prebuilt site/dist
```

Check that the environment details show the expected public URL. Open the preview **Visit**
URL printed by the deploy command and try the guide search and sample comparison. Publish
the same build to the existing production environment when ready.

```sh
aws amplifygen3 deploy --app blackout-docs --env production --prebuilt site/dist
```

Open the production **Visit** URL after the deployment succeeds. The environment URL stays
the same across deployments, so the links in the repository README continue to work.
[AWS deployment guide](https://docs.aws.amazon.com/amplify/latest/userguide/deploy-your-app-deployments.html) ·
[AWS environment URLs](https://docs.aws.amazon.com/amplify/latest/userguide/multi-environments.html)

### Upload a ZIP in the console

The console treats an uploaded ZIP as source. It needs `amplify.jsonc` with a `deploy`
section at the root of the archive, or the deployment fails with "No build configuration was
found for this deployment". From the repository root, build the guide, then package it:

```sh
node site/build.mjs
python3 site/package.py
```

`site/blackout-docs.zip` holds a generated `amplify.jsonc` and the built guide under `site/`.
Its install step does nothing and its build only copies `site/` to `dist/`, the output
directory, so the service needs no Node.js. In the Amplify console open **blackout-docs**,
choose **Deployments** → **New deployment**, select the environment and upload the archive.
[AWS manual deployment guide](https://docs.aws.amazon.com/amplify/latest/userguide/manual-deploys.html)

If the console uses a connected Git branch, push the committed site changes to the branch
tracked by the intended environment. The checked-in `amplify.jsonc` tells Amplify to run
`node site/build.mjs` and serve `site/dist/`.
[AWS Git deployment guide](https://docs.aws.amazon.com/amplify/latest/userguide/multi-environments.html)

Amplify hosts the HTML, CSS, scripts, and public examples. The QNX SDK, guest image, and
application tests run on your own development machine.
