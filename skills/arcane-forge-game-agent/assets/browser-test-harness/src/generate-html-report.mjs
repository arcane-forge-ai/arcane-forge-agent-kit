import path from 'node:path';
import process from 'node:process';
import { writeHtmlReport } from './report-html.mjs';

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index++) {
    const arg = argv[index];
    if (!arg.startsWith('--')) continue;
    const key = arg.slice(2);
    const next = argv[index + 1];
    if (!next || next.startsWith('--')) {
      args[key] = true;
    } else {
      args[key] = next;
      index++;
    }
  }
  return args;
}

const args = parseArgs(process.argv.slice(2));
if (!args['run-dir']) {
  throw new Error('Usage: npm run report:html -- --run-dir /path/to/test_result/run');
}

const output = await writeHtmlReport(path.resolve(args['run-dir']));
console.log(output);
