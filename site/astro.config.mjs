// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';
import bloodGrammar from './src/blood-grammar.mjs';

// https://astro.build/config
export default defineConfig({
	site: process.env.SITE_URL ?? 'http://localhost:4321',
	integrations: [
		starlight({
			title: 'Dracula',
			expressiveCode: { shiki: { langs: [bloodGrammar] } },
			description:
				'A small, fast Express/Hono-style web framework for Blood, built on pkg/http.',
			logo: { src: './src/assets/logo.svg', replacesTitle: false },
			favicon: '/favicon.svg',
			customCss: ['./src/styles/custom.css'],
			components: {
				PageTitle: './src/components/PageTitle.astro',
			},
			social: [
				{
					icon: 'github',
					label: 'GitHub',
					href: 'https://github.com/RanXom/dracula',
				},
			],
			tableOfContents: { minHeadingLevel: 2, maxHeadingLevel: 3 },
			sidebar: [
				{
					label: 'Start here',
					items: [
						{ label: 'Getting started', slug: 'getting-started' },
						{ label: 'Examples', slug: 'guides/examples' },
						{ label: 'Migration & escape hatches', slug: 'guides/migration' },
					],
				},
				{
					label: 'Core',
					items: [
						{ label: 'Routing', slug: 'guides/routing' },
						{ label: 'Middleware & groups', slug: 'guides/middleware' },
						{ label: 'Requests & responses', slug: 'guides/requests-responses' },
						{ label: 'Testing', slug: 'guides/testing' },
					],
				},
				{
					label: 'Web platform & streaming',
					items: [
						{ label: 'Static files, cookies & forms', slug: 'guides/web-platform' },
						{ label: 'Streaming & real-time', slug: 'guides/streaming' },
						{ label: 'Workers & shards', slug: 'guides/workers-shards' },
					],
				},
				{
					label: 'Production',
					items: [
						{ label: 'Operations & observability', slug: 'guides/operations' },
						{ label: 'Effectful services & contracts', slug: 'guides/effectful' },
					],
				},
				{
					label: 'Reference',
					items: [
						{ label: 'API reference', slug: 'reference/api' },
						{ label: 'Limits & compatibility', slug: 'reference/limits' },
					],
				},
			],
		}),
	],
});
