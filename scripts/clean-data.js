// First step of `npm run build` and `npm run dev`: check the packages are
// installed, then empty data/. The check comes first so a checkout without
// node_modules keeps its data/ and nothing gets fetched from the network.
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const { dependencies, devDependencies } = require(path.join(root, 'package.json'));
const missing = Object.keys({ ...dependencies, ...devDependencies }).filter(
  (name) => !fs.existsSync(path.join(root, 'node_modules', name, 'package.json'))
);

if (missing.length > 0) {
  console.error(`Missing packages: ${missing.join(', ')}. Run \`npm install\`, then build again.`);
  process.exit(1);
}

fs.rmSync(path.join(root, 'data'), { recursive: true, force: true });
