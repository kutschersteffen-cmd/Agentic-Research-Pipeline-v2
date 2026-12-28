import assert from 'node:assert/strict'
import { test } from 'node:test'

import { pageFiles } from '../src/lib/pagesAhead.ts'

test('the files of every page and of what it imports, each once, without what a page loads later', () => {
  const chunks = {
    'index.html': { file: 'assets/main.js', imports: ['_react.js'] },
    '_react.js': { file: 'assets/react.js' },
    '_table.js': { file: 'assets/table.js', css: ['assets/table.css'], imports: ['_react.js'] },
    'src/features/argus/Runs.tsx': { file: 'assets/Runs.js', css: ['assets/Runs.css'], imports: ['_table.js'], isDynamicEntry: true },
    'src/pages/Lab.tsx': { file: 'assets/Lab.js', imports: ['_table.js'], isDynamicEntry: true },
    'node_modules/mermaid/mermaid.js': { file: 'assets/mermaid.js', isDynamicEntry: true },
  }
  assert.deepEqual(pageFiles(chunks), [
    'assets/Runs.js', 'assets/Runs.css', 'assets/table.js', 'assets/table.css', 'assets/react.js', 'assets/Lab.js',
  ])
})
