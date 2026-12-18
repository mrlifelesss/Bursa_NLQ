# Bursa NLQ

Browse previews of published Tel Aviv Stock Exchange filings, then sign in to
read the full summaries and search announcements in natural language. The
React/Vite frontend uses Cognito sign-in and a FastAPI backend. DynamoDB
supplies search results, and a private S3 bucket holds approved portfolio
releases. Results with a published summary link to it by TASE filing ID.

## Local setup

Use Node.js 20.19+ or 22.12+ and Python 3.12. Run the frontend and backend in
separate terminals from the repository root.

```sh
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.server:app --reload --port 8000
```

```sh
npm ci --prefix nlq-for-tase-announcements
npm run dev --prefix nlq-for-tase-announcements
```

Open `http://localhost:3000`. Copy the frontend's `.env.example` to
`.env.local` and set `VITE_COGNITO_REGION` and `VITE_COGNITO_CLIENT_ID`.
The Vite proxy handles local API requests when `VITE_BACKEND_BASE` is empty.

Set these backend environment variables for real data and sign-in.

| Variable | Purpose |
| --- | --- |
| `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` | Existing Cognito pool and public app client. The client must allow password sign-in. |
| `PORTFOLIO_BUCKET` | Private S3 bucket containing a published release. |
| `ANNOUNCEMENTS_TABLE` | Defaults to `CompanyDisclosuresHebrew`. |
| `ANNOUNCEMENTS_REGION` | DynamoDB region. Defaults to the runtime AWS region or `us-east-1`. |
| `ANNOUNCEMENTS_FORM_INDEX`, `ANNOUNCEMENTS_DATE_INDEX`, `ANNOUNCEMENTS_DATE_PARTITION` | Set these only if the deployed index names or date partition differ from Bursa's defaults. |
| `CORS_ALLOW_ORIGINS` | Comma-separated origins for direct browser API access. The dev proxy uses the frontend's origin. |
| `GEMINI_API_KEY` | Optional backend-only NLQ parsing key. |

The runtime needs S3 GetObject under `portfolio/*` and DynamoDB read access
to the table and its search indexes, including BatchGetItem for indexes that
omit the filing ID.

### Optional Gemini key for AWS

Create a Secrets Manager secret in the same region as the SAM stack. Use an AWS
CLI profile configured for that region, or pass `--region` with the stack's
region. The AWS CLI reads the key directly from the TASE credentials file and
prints the secret ARN.

```powershell
aws secretsmanager create-secret --name bursa/staging/gemini --secret-string 'file://G:/tase_project/credentials/gemini.txt' --query ARN --output text
```

Use the ARN as the SAM deployment parameter `GeminiSecretArn`. The deploying
identity or CloudFormation execution role needs `secretsmanager:GetSecretValue`
for that secret. SAM resolves it to the backend Lambda's `GEMINI_API_KEY`.
Leave `GeminiSecretArn` blank to use heuristic parsing. When you rotate the key,
apply a stack update that updates the Lambda so CloudFormation resolves the
current value.

[CloudFormation Secrets Manager references](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/dynamic-references-secretsmanager.html)

## Daily summaries on PC2

The 16:30 **TASE summ apply+export** task applies incoming versions and builds
the complete JSON snapshot. The separate **TASE portfolio follow-up** task
starts at 17:00 local time and retries failures three times at 20-minute
intervals. Run it under the account that can read the share and access the
chosen AWS profile. It starts in local validation mode.

The follow-up requires matching positive version numbers in
`G:\tase-share\inbox\summ_test\LATEST`, `summ_test_db\last_exported.txt` and
the read-only `summ_test_db\summaries.sqlite` metadata. It reads exactly
`summ_test_db\site_export_v<N>`. Missing or incomplete exports fail the job.
Check `logs/daily-portfolio.log` in this repository and `summ_test_db\daily.log`
on the share. Preserve the PC2 batch file fixes when refreshing it from PC1.
The corrected script writes the marker via a temporary file and atomic rename.
The old `echo %LATEST%>` left an empty file for single-digit versions. The
corrected cleanup sorts by modification time and protects the active export.

### Preflight and rollout

From this repository in PowerShell, check a completed daily export locally
and compare it with staging. The dry run reads S3 without writing.

```powershell
$python = '..\env\Scripts\python.exe'
$archive = '1121cece0c114e4da85404f5d2c5bc5b'
$bucket = 'staging-portfoliobucket-0wflw5sesuvo'
& $python scripts/daily_portfolio.py --validate-only
& $python scripts/daily_portfolio.py --dry-run --bucket $bucket --archive-release $archive
```

For a manual preflight before the first scheduled export, version 3 has a
different folder name. This example applies only while SQLite is on version 3.

```powershell
$data = 'G:\tase-share\inbox\summ_test_db'
& $python backend/publish_portfolio.py "$data\site_export_test3" --source-db "$data\summaries.sqlite" --source-version 3 --min-reports 50000 --dry-run --bucket $bucket --archive-release $archive
```

1. Deploy the updated SAM API and Amplify frontend against the small existing
   catalog first. Confirm paginated requests return `total` and `catalog_total`.
2. Review the dry-run counts and any `site_export_v<N>.dropped.json`. Publish
   a completed staging version with the command below. Test pagination, a
   guest deep link, a signed-in report with a note, a historical PDF, and NLQ
   links. Repeat the preflight and checks for the production stack using its
   own bucket before enabling automatic publication there.
3. Re-register the follow-up with the chosen mode and bucket. Each registration
   replaces just that task. Use `-Mode Validate` alone to return to offline
   validation or `-Mode DryRun` with the bucket and archive to plan daily.

```powershell
& $python scripts/daily_portfolio.py --publish --bucket $bucket --archive-release $archive
# Only after verifying the release in the intended environment
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File scripts/register_daily_portfolio.ps1 -Mode Publish -Bucket $bucket -ArchiveRelease $archive
```

### What the publisher preserves

The fixed historical release supplies 1,131 reports and their original PDFs.
The daily snapshot replaces only the PC2 reports. A change in colour, source
URL, educational note or summary creates a new detail object. Unchanged
details are referenced by their original release IDs. **Retain those release
folders in S3**, including the historical archive. The active pointer changes
only when uploads and catalog creation succeed and the pointer still matches
the one read at the start. Running publish again with the same active version
skips the upload.

The daily job requires at least 50,000 incoming reports. The publisher blocks
stale versions, route conflicts, inactive filings, unconfirmed withdrawals
and removal of more than 5% of the prior PC2 reports. Investigate a refusal
before retrying. The standalone `--validate-only` mode checks a local export.
Use `--dry-run` with a destination to check against that bucket's active catalog.

The publishing identity needs GetBucketPublicAccessBlock, GetObject, and
PutObject for the portfolio prefix, plus AbortMultipartUpload for interrupted
multipart PDF uploads. It validates the manifest, report IDs, contents and
referenced PDFs. The active release changes after the upload succeeds.
Save the returned release ID. Before rolling back, return the follow-up to
validation mode so it cannot automatically reapply the problem version.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File scripts/register_daily_portfolio.ps1 -Mode Validate
& $python backend/publish_portfolio.py --activate RELEASE_ID --bucket $bucket
```

### Preview API

Use `GET /portfolio/previews?limit=30&offset=0` for public metadata and Tier 1
text. Filter with `q`, `form`, `company` and sort by `newest`, `oldest` or
`company`. The first page includes companies and forms. Pass `release` on later
pages and restart on HTTP 409. The maximum page size is 100. Unpaged requests
over 2,000 matches fail. Use `?form_slug=t049&page_id=H123` for one preview.
Member-only endpoints serve full text, educational notes, signed archive PDF
links, NLQ and suggestions. Signed links expire after five minutes. Direct
MAYA file URLs are public metadata.

## Stage and cut over

1. Provision a separate Amplify staging app and pick its HTTPS origin.
   Run SAM from the repository root with a separate stack name. Use the same
   Cognito pool and public app client as Bursa to verify existing accounts.

   ```sh
   sam build --template-file backend/sam/template.yaml --use-container
   sam deploy --guided --stack-name bursa-merged-staging --capabilities CAPABILITY_IAM
   ```

   Set `AllowedOrigin`, `CognitoUserPoolId`, `CognitoAppClientId`, and the
   DynamoDB table name. The stack outputs the API URL and private portfolio
   bucket name. For an existing environment, use its current stack and bucket.
2. Set `VITE_BACKEND_BASE` to the stack's API URL. Set the two frontend Cognito
   variables to the matching client and region. Build with `amplify.yml`.
   Add this 200 rewrite in Amplify Hosting for direct navigation and reloads.

   ```json
   [{"source":"</^[^.]+$/>","target":"/index.html","status":"200","condition":null}]
   ```

   [Amplify Hosting rewrite reference](https://docs.aws.amazon.com/amplify/hosting/userguide/redirect-rewrite-examples.html)
3. Verify a guest preview and direct guest API denial. Sign in with an existing
   account, then exercise signup and confirmation with a test address. Check
   resume after login, PDF opening, a matched filing, an unmatched filing,
   zero results, and logout. Check report counts and one result from each
   DynamoDB search index. Monitor API Gateway and Lambda errors during the
   rollout and check the guest and member flows after switching traffic.
4. Use the production stack with the production Amplify origin and deploy the
   merged frontend before publishing a large release. Before merging to
   `main`, update or disable the legacy ECR workflows that deploy from
   `main`, so the original backend stays available during cutover.
5. Keep the legacy site's selective redirects. Generate the migrated paths
   from the active production snapshot into a new file.

   ```sh
   python -m scripts.export_portfolio_routes --bucket PRODUCTION_BUCKET_NAME --out merged-report-paths.new.json
   ```

   Review the changes before updating `src/merged-report-paths.json` in the
   legacy site. Verify a migrated bookmark and a legacy-only bookmark after
   deployment. Keep the legacy-only reports available on the old site.

## Checks

```sh
npm run check --prefix nlq-for-tase-announcements
npm run build --prefix nlq-for-tase-announcements
# Node 22.18+ for native TypeScript imports
node --test nlq-for-tase-announcements/portfolio/catalog.test.mjs
python -m pip install httpx
python -m unittest discover -s backend/tests -v
```
