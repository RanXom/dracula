import type { APIRoute, GetStaticPaths } from 'astro';
import { getCollection, type CollectionEntry } from 'astro:content';
import { readFile } from 'node:fs/promises';
import path from 'node:path';

type RawProps = { entry: CollectionEntry<'docs'> };

function parseSource(source: string) {
	const match = source.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?/);
	const frontmatter = match ? match[1] : '';
	const body = match ? source.slice(match[0].length) : source;
	const title = frontmatter.match(/^title:\s*(.+)$/m)?.[1]?.replace(/^['"]|['"]$/g, '').trim();
	const description = frontmatter
		.match(/^description:\s*(.+)$/m)?.[1]
		?.replace(/^['"]|['"]$/g, '')
		.trim();
	return { title, description, body: body.trim() };
}

export const getStaticPaths: GetStaticPaths = async () => {
	const entries = await getCollection('docs');
	return entries
		.filter((entry) => entry.id !== 'index' && !entry.id.endsWith('/index'))
		.map((entry) => ({ params: { slug: entry.id }, props: { entry } }));
};

export const GET: APIRoute = async ({ props }) => {
	const { entry } = props as RawProps;
	const filePath = path.join(process.cwd(), 'src/content/docs', `${entry.id}.md`);
	const source = await readFile(filePath, 'utf8');
	const { title, description, body } = parseSource(source);
	const header = [title ? `# ${title}` : '', description ? `> ${description}` : ''].filter(Boolean).join('\n\n');
	const markdown = `${header}${header ? '\n\n' : ''}${body}\n`;
	return new Response(markdown, {
		headers: {
			'Content-Type': 'text/markdown; charset=utf-8',
			'Cache-Control': 'public, max-age=300',
		},
	});
};
