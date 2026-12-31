# Flight Replay search-engine freshness

Generate static statistics and the sitemap with:

    python3 scripts/seo/build_seo.py <site-tree>

Set FR_SEO_STATE to choose the directory holding the manifest and submission state.

## Deploying and notifying search engines

assemble_and_verify.sh runs /workspace/flight-replay-archive/seo/build_seo.py before verify_stage.py.
This generates static catalog statistics on /, /flights/ and /llms.txt, writes /api/summary.json,
and generates sitemap.xml. Staging does not commit the lastmod manifest or notify search engines.

Deployment remains manual. The parent deployer can use one command for a staged and tested tree:

    /workspace/flight-replay-archive/seo/deploy_and_notify.sh <tree> <wrangler-directory>

The wrangler directory must contain package.json ({}) and a functions symlink to <tree>/functions.
This command takes /workspace/flight-replay-deploy.lock, checks that the tree is newer than the live
build, deploys to Cloudflare Pages, waits 50 seconds, verifies the live files and sends IndexNow
notifications. Write the usual DEPLOYED marker after checking the deployment.

If deploying manually with wrangler, after the deployment is live run:

    /workspace/flight-replay-archive/seo/post_deploy.sh <tree>

Every future deployment, including new-launch and manual builds, must finish with post_deploy.sh.
It compares the live summary, sitemap, home page, catalog, llms.txt and IndexNow file with the given
tree. If they differ, it exits without updating the manifest or sending anything. Otherwise it commits
/workspace/flight-replay-archive/seo/lastmod_manifest.json and sends only added, changed or removed
URLs, plus sitemap.xml. The home page and catalog are included when their own content changed.
The first successful submission sends every sitemap URL. HTTP 200 and 202 are accepted.
Responses are logged to /workspace/flight-replay-archive/seo/indexnow.log.
If notification fails, rerun the same post_deploy.sh command; unsent URLs remain pending.

run_pipeline.sh also runs seo/catch_up.py as a fallback. After the initial submission, it checks the
newest DEPLOYED marker and submits that tree only if it matches the live site. This fallback never deploys.
Use post_deploy.sh <tree> --dry-run to verify and preview a submission.

Lastmod is based on SHA-256 hashes of page content. Flight pages also include their telemetry data,
insights and CSV files. Interactive main pages include their own scripts and the flight index.
Cache-busting build tags, displayed build dates and incidental family baseline size changes are ignored.
Dates use YYYY-MM-DD in America/New_York and change only when the content hash changes.
Sitemaps include canonical pages and exclude redirects, 404 and noindex pages.
