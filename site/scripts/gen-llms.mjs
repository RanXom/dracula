// Generate /llms.txt, /llms-full.txt and raw Markdown copies after `astro build`.
import { promises as fs } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const docsDir = path.join(root, 'src/content/docs');
const distDir = path.join(root, 'dist');
const baseUrl = (process.env.SITE_URL ?? 'http://localhost:4321').replace(/\/$/, '');

async function walk(dir) {
	const out = [];
	const entries = await fs.readdir(dir, { withFileTypes: true });
	for (const entry of entries) {
		const full = path.join(dir, entry.name);
		if (entry.isDirectory()) out.push(...(await walk(full)));
		else if (/\.(md|mdx)$/.test(entry.name)) out.push(full);
	}
	return out;
}

function parseDoc(source) {
	const match = source.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
	const frontmatter = match ? match[1] : '';
	const body = match ? source.slice(match[0].length) : source;
	const title = frontmatter.match(/^title:\s*(.+)$/m)?.[1]?.replace(/^['"]|['"]$/g, '').trim();
	const description = frontmatter
		.match(/^description:\s*(.+)$/m)?.[1]
		?.replace(/^['"]|['"]$/g, '')
		.trim();
	return { title: title ?? '', description: description ?? '', body: body.trim() };
}

function slugOf(file) {
	const rel = path.relative(docsDir, file).replace(/\\/g, '/');
	const stem = rel.replace(/\.(md|mdx)$/, '').replace(/(^|\/)index$/, '');
	return stem === '' ? '' : stem;
}

function urlOf(slug) {
	return slug === '' ? '/' : `/${slug}/`;
}

const files = (await walk(docsDir)).sort((a, b) => slugOf(a).localeCompare(slugOf(b)));
const docs = [];
for (const file of files) {
	const source = await fs.readFile(file, 'utf8');
	const meta = parseDoc(source);
	const slug = slugOf(file);
	const isMdx = file.endsWith('.mdx');
	docs.push({ ...meta, slug, url: urlOf(slug), raw: !isMdx, source });
}

const landing = docs.find((d) => d.slug === '');
const groups = [
	{ heading: 'Start here', test: (s) => ['getting-started', 'guides/examples', 'guides/migration'].includes(s) },
	{ heading: 'Core', test: (s) => ['guides/routing', 'guides/middleware', 'guides/requests-responses', 'guides/testing'].includes(s) },
	{ heading: 'Web platform & streaming', test: (s) => ['guides/web-platform', 'guides/streaming', 'guides/workers-shards'].includes(s) },
	{ heading: 'Production', test: (s) => ['guides/operations', 'guides/effectful'].includes(s) },
	{ heading: 'Reference', test: (s) => s.startsWith('reference/') },
];

let index = '# Dracula\n\n';
index +=
	'> A small, fast Express/Hono-style web framework for Blood, built on pkg/http.\n\n';
index += `Docs: ${baseUrl}/\n`;
index += `Full Markdown for agents: ${baseUrl}/llms-full.txt\n\n`;
if (landing?.description) index += `${landing.description}\n\n`;

indexes: for (const group of groups) {
	const items = docs.filter((d) => d.slug !== '' && group.test(d.slug));
	if (items.length === 0) continue;
	index += `## ${group.heading}\n\n`;
	for (const doc of items) {
		const line = doc.description ? `: ${doc.description}` : '';
		const raw = doc.raw ? ` (raw: ${baseUrl}/raw/${doc.slug}.md)` : '';
		index += `- [${doc.title}](${baseUrl}${doc.url})${line}${raw}\n`;
	}
	index += '\n';
}
index += '## Optional\n\n';
index += `- [API reference](${baseUrl}/reference/api/): Full public API, types and caps.\n`;
index += `- [Limits & compatibility](${baseUrl}/reference/limits/): Fixed caps, gaps and escape hatches.\n`;
index += `- [GitHub repository](https://github.com/RanXom/dracula)\n`;

let full = '# Dracula documentation (full)\n\n';
full += `Source: ${baseUrl}\n\n`;
for (const doc of docs) {
	if (doc.slug === '' || !doc.raw) continue;
	full += `---\n\n# ${doc.title}\n\nURL: ${baseUrl}${doc.url}\n\n${doc.body}\n\n`;
}

await fs.mkdir(distDir, { recursive: true });
await fs.writeFile(path.join(distDir, 'llms.txt'), index);
await fs.writeFile(path.join(distDir, 'llms-full.txt'), full);

for (const doc of docs) {
	if (!doc.raw || doc.slug === '') continue;
	const rawPath = path.join(distDir, 'raw', `${doc.slug}.md`);
	await fs.mkdir(path.dirname(rawPath), { recursive: true });
	await fs.writeFile(rawPath, doc.source);
}

console.log(`wrote llms.txt, llms-full.txt (${docs.length} pages) and raw markdown`);
