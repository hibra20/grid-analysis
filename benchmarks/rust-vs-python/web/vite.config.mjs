// Built with the product's own toolchain and library versions (frontend/node_modules); nothing is installed here.
import { resolve } from 'node:path';

const here = import.meta.dirname;
const modules = resolve(here, '../../../frontend/node_modules');

export default {
  root: here,
  base: './',
  resolve: {
    alias: ['react-dom', 'react', 'echarts', 'dompurify'].map((name) => ({
      find: new RegExp(`^${name}(/.*)?$`), replacement: `${modules}/${name}$1`,
    })),
  },
  oxc: { jsx: { runtime: 'automatic' } },
  build: { outDir: resolve(here, 'dist'), emptyOutDir: true, chunkSizeWarningLimit: 2000 },
};
