import { readFile, mkdir, writeFile } from 'node:fs/promises';
import { compileTemplate } from 'vue/compiler-sfc';

const source = await readFile(new URL('./app.html', import.meta.url), 'utf8');
const result = compileTemplate({ source, filename: 'app.html', id: 'magx' });
if (result.errors.length) throw Error(result.errors.join('\n'));
await mkdir(new URL('./.generated/', import.meta.url), { recursive: true });
await writeFile(new URL('./.generated/template.js', import.meta.url), result.code);
