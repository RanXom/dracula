// Check internal href/src targets in the built static site.
import { promises as fs } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.join(root, 'dist');

async function walk(dir) {
	const out = [];
	const entries = await fs.readdir(dir, { withFileTypes: true });
	for (const entry of entries) {
		const full = path.join(dir, entry.name);
		if (entry.isDirectory()) out.push(...(await walk(full)));
		else if (/\.(html|md)$/.test(entry.name)) out.push(full);
	}
	return out;
}

function decodeEntities(value) {
	return value
		.replace(/&amp;/g, '&')
		.replace(/&quot;/g, '"')
		.replace(/&#39;|&#x27;/g, "'");
}

async function exists(file) {
	try {
		const stat = await fs.stat(file);
		return stat.isFile();
	} catch {
		return false;
	}
}

const failures = [];
for (const file of ['llms.txt', 'llms-full.txt']) {
	if (!(await exists(path.join(dist, file)))) failures.push(`missing /${file}`);
}

const htmlFiles = (await walk(dist)).filter((f) => f.endsWith('.html'));
for (const file of htmlFiles) {
	const html = await fs.readFile(file, 'utf8');
	const refs = [...html.matchAll(/(?:href|src)="([^"]+)"/g)].map((m) => m[1]);
	for (const rawRef of refs) {
		const ref = decodeEntities(rawRef).trim();
		if (!ref || ref.startsWith('#') || ref.startsWith('//')) continue;
		if (/^(https?:|mailto:|tel:|data:|javascript:)/i.test(ref)) continue;
		const clean = ref.split('#')[0].split('?')[0];
		if (!clean) continue;
		let target = clean;
		if (!target.startsWith('/')) {
			const base = path.dirname(path.relative(dist, file)).replace(/\\/g, '/');
			target = path.posix.normalize(`/${base}/${target}`);
		}
		const targetPath = path.resolve(dist, `.${target}`);
		if (!targetPath.startsWith(dist)) continue;
		let ok = false;
		if (target.endsWith('/')) ok = await exists(path.join(targetPath, 'index.html'));
		else ok =
			(await exists(targetPath)) ||
			(await exists(path.join(targetPath, 'index.html'))) ||
			(await exists(`${targetPath}.html`));
		if (!ok) failures.push(`${path.relative(dist, file)} -> ${ref}`);
	}
}

if (failures.length > 0) {
	console.error(`found ${failures.length} broken internal reference(s):`);
	for (const failure of [...new Set(failures)].sort()) console.error(`  ${failure}`);
	process.exit(1);
}
console.log(`checked ${htmlFiles.length} HTML files: no broken internal links`);
