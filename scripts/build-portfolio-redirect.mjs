import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const [targetOrigin, outputDir] = process.argv.slice(2);
if (!targetOrigin || !outputDir) {
  throw new Error('Usage: node scripts/build-portfolio-redirect.mjs https://merged.example.com dist/portfolio-redirect');
}
const target = new URL(targetOrigin);
if (target.protocol !== 'https:' || targetOrigin.replace(/\/$/, '') !== target.origin) {
  throw new Error('Provide the merged HTTPS origin without a path, query, or credentials.');
}

// The browser must read the old hash because HTTP redirects cannot inspect it.
const html = `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TASE reports moved to Bursa NLQ</title>
<p><a href="${target.origin}">Open TASE reports on Bursa NLQ</a></p>
<script>
  const oldPath = location.hash.slice(1) || location.pathname;
  const knownPage = ['/', '/reports', '/about'].includes(oldPath);
  const knownReport = /^\\/reports\\/[A-Za-z0-9][A-Za-z0-9_-]{0,127}\\/[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(oldPath);
  location.replace(${JSON.stringify(target.origin)} + (knownPage || knownReport ? oldPath : '/'));
</script>
</html>
`;

await mkdir(outputDir, { recursive: true });
await writeFile(join(outputDir, 'index.html'), html);
