const LEFT_OUT = new Set("the of and & ag se sa n nv plc inc corp co com ltd limited group holding holdings company corporation class a b h".split(" "));
const plain = (word: string) => word.replace(/[.,]/g, "").toLowerCase();

/** The first letters of the first two words of a company's name that are not a legal form or filler; of the name when nothing else is in it. */
export function companyInitials(name: string): string {
  const words = name.split(/\s+/).filter((word) => /[\p{L}\p{N}]/u.test(word));
  const telling = words.filter((word) => !LEFT_OUT.has(plain(word)));
  const chosen = telling.length ? telling.slice(0, 2) : words.slice(0, 1);
  return chosen.map((word) => word.match(/[\p{L}\p{N}]/u)![0]).join("").toUpperCase();
}
