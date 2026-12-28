/** One entry of the build's file list (`build.manifest` in vite.config.ts). */
interface Chunk { file: string; css?: string[]; imports?: string[]; isDynamicEntry?: boolean }

/** The files of every page, with what they import: without libraries a page loads later by itself, such as the diagrams. */
export function pageFiles(chunks: Record<string, Chunk>): string[] {
  const seen = new Set<string>()
  const add = (key: string) => {
    if (seen.has(key)) return
    seen.add(key)
    chunks[key].imports?.forEach(add)
  }
  Object.keys(chunks).filter((key) => key.startsWith('src/') && chunks[key].isDynamicEntry).forEach(add)
  return [...new Set([...seen].flatMap((key) => [chunks[key].file, ...(chunks[key].css ?? [])]))]
}

/** Has the browser fetch the code of every page while it is idle, so that opening a screen waits only for its data. It only
 *  stores the files: importing a page here would also apply its styles to the screens that are open. */
export async function fetchPagesAhead(): Promise<void> {
  const answer = await fetch(`${import.meta.env.BASE_URL}pages.json`)
  if (!answer.ok) return
  for (const file of pageFiles(await answer.json())) {
    const link = document.createElement('link')
    link.rel = 'prefetch'
    link.href = import.meta.env.BASE_URL + file
    document.head.append(link)
  }
}
