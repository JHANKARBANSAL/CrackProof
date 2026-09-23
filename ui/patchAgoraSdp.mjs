// Agora 4.24.8 rejects the hyphen in Chrome's new goog-sped-v1 ICE option.
// Parse ICE options as SDP tokens, preserving the negotiated SDP unchanged.
// Fail the build on SDK changes so this compatibility patch cannot drift silently.
export function patchAgoraSdp(source) {
  const match = source.match(/parseIceOptions\(e\)\{.*?this\.attributes\.iceOptions=t\}/);
  if (!match || !match[0].includes('t.push(this.extractOneOrMore(e,E))')) {
    throw new Error('Review the Agora ICE-options compatibility patch for this SDK version.');
  }
  return source.replace(match[0], match[0].replace('this.extractOneOrMore(e,E)', 'this.extract(e,this.consumeToken)'));
}
