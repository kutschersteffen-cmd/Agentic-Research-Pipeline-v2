import { expect, test } from 'claude-code/testing'

import { threads } from './threads'

const PANE = {
  plugin: 'threads-pane',
  component: 'Pane',
  requestId: 'arp-threads',
  props: {
    title: 'Meine ARP-Threads',
    isFocused: false,
    bodyColumns: 40,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

test('every thread is a link to its session, on every surface', async $ => {
  for (const surface of ['terminal', 'desktop', 'vscode', 'mobile'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    for (const { topic, session } of threads) {
      const link = await ui.find({ type: 'Link', text: topic })
      expect(link?.props.href).toBe(`https://claude.ai/code/${session}`)
    }
    await ui.unmount()
  }
})

test('the pane opens at session start and on /threads', async ($, on) => {
  const opened: string[] = []
  on('command.register', () => ({ value: { command: 'threads' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('ui.open', (_, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })

  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await $.command.run({
    command: 'threads',
    args: '',
    origin: { kind: 'composer' },
    presentation: { isFullscreen: false, columns: 80 },
  })

  expect(opened).toEqual(['arp-threads', 'arp-threads'])
})
