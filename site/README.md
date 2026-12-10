# Blackout documentation site

This static site contains the developer guide and copies of the repository's public sample
reports and scenarios. Edit the guide in `public/index.html`. The build stages the published
files in `site/dist/`.

## Build and preview

From the repository root, use Node.js 22 or later to build the guide. Preview it with
Python's local HTTP server.

```sh
node site/build.mjs
python3 -m http.server 8080 --bind 127.0.0.1 --directory site/dist
```

Open `http://127.0.0.1:8080/`. Try the search box, copy a code block, and open the sample
comparison. You can also open `site/dist/index.html` from your file manager.

## Publish to AWS Amplify

### Upload a ZIP in the console

Upload `site/blackout-docs.zip` from the local build handoff, or regenerate it from the
repository root.

```sh
node site/build.mjs
(cd site/dist && python3 -m zipfile -c ../blackout-docs.zip .)
```

In the Amplify console, choose **Create new app**, then **Deploy without Git**. Choose
**Drag and drop**, supply your app and branch names, and upload the ZIP. Choose **Save and
deploy**, then open the URL Amplify displays. The archive puts `index.html` at its root.
[AWS manual deployment guide](https://docs.aws.amazon.com/amplify/latest/userguide/manual-deploys.html)

### Deploy with the Amplify Gen 3 CLI

Use a current AWS CLI v2 with the `amplifygen3` command. The checked-in
`amplify.jsonc` configures the app name `blackout-docs`, the build command, and the
output directory. Choose a different name in that file if the name belongs to another app
in your account.

```sh
node site/build.mjs
aws amplifygen3 app list
aws amplifygen3 deploy --prebuilt site/dist --env preview
```

Open the **Visit** URL from the deployment output. After checking the preview, use the same
prebuilt command with `--env production` when you are ready to publish. For a source build,
run `aws amplifygen3 deploy --env preview` from the repository root. The included
`.amplifyignore` limits the source upload to the documentation and its build inputs.
[AWS CLI deployment reference](https://docs.aws.amazon.com/cli/latest/reference/amplifygen3/deploy.html)

Amplify hosts the HTML, CSS, scripts, and public examples. The QNX SDK, guest image, and
application tests run on your own development machine.
