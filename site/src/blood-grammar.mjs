// Minimal TextMate grammar so Blood code blocks highlight cleanly in Starlight.
export default {
	name: 'blood',
	displayName: 'Blood',
	scopeName: 'source.blood',
	fileTypes: ['blood'],
	patterns: [
		{ include: '#comments' },
		{ include: '#annotations' },
		{ include: '#strings' },
		{ include: '#numbers' },
		{ include: '#function-defs' },
		{ include: '#keywords' },
		{ include: '#types' },
		{ include: '#operators' },
	],
	repository: {
		comments: {
			patterns: [
				{ name: 'comment.line.double-slash.blood', match: '//.*$' },
				{ name: 'comment.block.blood', begin: '/\\*', end: '\\*/' },
			],
		},
		annotations: {
			patterns: [
				{
					name: 'meta.annotation.blood',
					match: '@[A-Za-z_][A-Za-z0-9_.]*',
				},
			],
		},
		strings: {
			patterns: [
				{
					name: 'string.quoted.raw.blood',
					begin: 'r#+"',
					end: '"#+',
				},
				{
					name: 'string.quoted.double.blood',
					begin: '"',
					end: '"',
					patterns: [
						{ name: 'constant.character.escape.blood', match: '\\\\.' },
						{ name: 'meta.interpolation.blood', begin: '\\$[A-Za-z_][A-Za-z0-9_]*', end: '(?![A-Za-z0-9_])' },
					],
				},
			],
		},
		numbers: {
			patterns: [
				{
					name: 'constant.numeric.blood',
					match: '\\b(?:0x[0-9a-fA-F_]+|[0-9][0-9_]*(?:\\.[0-9][0-9_]*)?(?:u8|u16|u32|u64|i8|i16|i32|i64|usize|f32|f64)?)\\b',
				},
			],
		},
		'function-defs': {
			patterns: [
				{
					name: 'entity.name.function.blood',
					match: '\\b(fn)\\s+([A-Za-z_][A-Za-z0-9_]*)',
					captures: {
						1: { name: 'storage.type.function.blood' },
						2: { name: 'entity.name.function.blood' },
					},
				},
			],
		},
		keywords: {
			patterns: [
				{
					name: 'keyword.control.blood',
					match: '\\b(if|else|match|while|for|in|loop|break|continue|return|try|catch|fail|defer)\\b',
				},
				{
					name: 'storage.type.blood',
					match: '\\b(pub|priv|fn|let|mut|const|struct|enum|impl|trait|service|layer|provide|needs|fails|move|view|shareable|extern|test|namespace|use|derive|package|workspace|grant|granted)\\b',
				},
				{
					name: 'constant.language.blood',
					match: '\\b(true|false|Option|Result|None|Some|Ok|Err)\\b',
				},
			],
		},
		types: {
			patterns: [
				{
					name: 'support.type.primitive.blood',
					match: '\\b(u8|u16|u32|u64|i8|i16|i32|i64|usize|f32|f64|bool|str|void)\\b',
				},
				{
					name: 'support.type.blood',
					match: '\\b[A-Z][A-Za-z0-9_]*\\b',
				},
			],
		},
		operators: {
			patterns: [
				{ name: 'keyword.operator.blood', match: '(->|=>|\\?\\?|\\?|\\.\\.|=|==|!=|<=|>=|&&|\\|\\||[+\\-*/%<>!&|])' },
			],
		},
	},
};
