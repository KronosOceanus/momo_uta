const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {fileURLToPath, pathToFileURL} = require('node:url');
const {SourceTextModule, SyntheticModule} = require('node:vm');

const staticDir = resolve(process.env.MOMO_TEST_STATIC || resolve(__dirname, '../../src/momo_player/static'));

async function loadModule(context, entry, substitute = () => undefined) {
  // A fresh graph for each fixture, with one module instance per URL in that graph.
  const modules = new Map();
  function getModule(url) {
    if (!modules.has(url.href)) {
      modules.set(url.href, new SourceTextModule(readFileSync(fileURLToPath(url), 'utf8'), {
        context,
        identifier: url.href,
        initializeImportMeta(meta) { meta.url = url.href; },
      }));
    }
    return modules.get(url.href);
  }
  const rootUrl = pathToFileURL(resolve(staticDir, entry));
  const root = getModule(rootUrl);
  await root.link((specifier, importer) => {
    if (!specifier.startsWith('./') && !specifier.startsWith('../')) {
      throw new Error(`Unsupported frontend import ${specifier} in ${importer.identifier}`);
    }
    const url = new URL(specifier, importer.identifier);
    if (importer.identifier === rootUrl.href) {
      const exports = substitute(specifier);
      if (exports) return new SyntheticModule(Object.keys(exports), function () {
        for (const [key, value] of Object.entries(exports)) this.setExport(key, value);
      }, {context, identifier: url.href});
    }
    return getModule(url);
  });
  await root.evaluate();
  return root.namespace;
}

module.exports = {loadModule, staticDir};
