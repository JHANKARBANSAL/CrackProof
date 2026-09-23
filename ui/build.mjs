import { build } from 'esbuild';
import { readFile, copyFile, mkdir } from 'node:fs/promises';
import { patchAgoraSdp } from './patchAgoraSdp.mjs';

await mkdir('ui/vendor', { recursive: true });
for (const name of ['react', 'react-dom']) {
  await copyFile(`node_modules/${name}/umd/${name}.production.min.js`, `ui/vendor/${name}.production.min.js`);
}
await build({ entryPoints: ['ui/src/App.jsx'], bundle: true, minify: true, outfile: 'ui/app.bundle.js' });
await build({ entryPoints: ['ui/src/voice/agoraClient.js'], bundle: true, minify: true,
  format: 'iife', globalName: 'CrackProofVoice', outfile: 'ui/live-voice.bundle.js', plugins: [{
    name: 'agora-ice-token-compatibility', setup(builder) {
      builder.onLoad({ filter: /AgoraRTC_N-production\.js$/ }, async ({ path }) => ({
        contents: patchAgoraSdp(await readFile(path, 'utf8')), loader: 'js'
      }));
    }
  }] });
