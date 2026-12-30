import type { EngineInterface, Register } from 'claude-code'

import { threads } from './threads'

const PANE = 'arp-threads'

const open = ($: EngineInterface) => $.ui.open({ id: PANE, title: 'Meine ARP-Threads' })

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'threads', description: 'Show my selected ARP threads in a pane' })
    void open($)
    return next(e)
  })

  on('command.run', { command: 'threads' }, async $ => {
    await open($)
    return { text: 'Threads pane opened.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, ($, e) => {
    const { Box, Link, Text } = $.ui.resolve(e)

    return (
      <Box flexDirection="column" gap={1}>
        {threads.map(({ topic, title, session }) => (
          <Box flexDirection="column">
            <Text bold>
              <Link href={`https://claude.ai/code/${session}`}>{topic}</Link>
            </Text>
            <Text dimColor>{title}</Text>
          </Box>
        ))}
      </Box>
    )
  })
}
