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

## Publish an approved export

Generate the export in the TASE project. From this repository, point the
publisher at that finished export directory.

```sh
python backend/publish_portfolio.py /path/to/site_export --validate-only
python backend/publish_portfolio.py /path/to/site_export --publish --bucket PORTFOLIO_BUCKET_NAME
```

The publishing identity needs GetBucketPublicAccessBlock, GetObject, and
PutObject for the portfolio prefix, plus AbortMultipartUpload for interrupted
multipart PDF uploads. It validates the manifest, report IDs, contents and
referenced PDFs. The active release changes after the upload succeeds.
Save the returned release ID. To roll back, activate an earlier published ID.

```sh
python backend/publish_portfolio.py --activate RELEASE_ID --bucket PORTFOLIO_BUCKET_NAME
```

The public `GET /portfolio/previews` response contains approved metadata and
Tier 1 text. Report detail, PDF links, search and suggestions accept Cognito
access tokens. PDF links expire after five minutes.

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
   bucket name. Publish an approved staging export to that bucket.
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
4. Provision the production stack with the production Amplify origin and
   publish the approved release there. Deploy the merged frontend after
   setting its API URL to the verified merged stack. Before merging to
   `main`, update or disable the legacy ECR workflows that deploy from
   `main`, so the original backend stays available during cutover.
5. Replace the old portfolio site's build with the generated redirect page.
   Its script reads the old bookmark's fragment and opens the corresponding
   report on the merged site.

   ```sh
   node scripts/build-portfolio-redirect.mjs https://merged.example.com dist/portfolio-redirect
   ```

   Publish that directory as the old site's entire artifact. Remove the old
   public `/data/` files from its origin, invalidate their CDN caches, and
   verify that the old JSON and PDFs are unavailable through their former URLs.
   Verify an old `#/reports/{form_slug}/{page_id}` bookmark. Users on a new
   hostname sign in again with their existing accounts. Keep the prior
   working API and frontend configurations for rollback while serving data
   under the approved access rules.

## Checks

```sh
npm run check --prefix nlq-for-tase-announcements
npm run build --prefix nlq-for-tase-announcements
python -m pip install httpx
python -m unittest discover -s backend/tests -v
```
