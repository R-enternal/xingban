import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

const productName = readFileSync(new URL('../product-name.txt', import.meta.url), 'utf8').replace(/^\uFEFF/, '').trim();
const escapeHtml = (text) => text.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#x27;' }[c]));

// 开发时 index.html 由 Vite 直接提供，没有后端来填 __PRODUCT_NAME__，所以就地替换；
// 构建产物保留占位符，交给 backend/main.py 在每次请求时按 product-name.txt 填入。
const productNameInDev = {
  name: 'product-name-in-dev',
  apply: 'serve',
  transformIndexHtml: (html) => html.replaceAll('__PRODUCT_NAME__', escapeHtml(productName)),
};

// Keep OCR language files local in both the desktop build and the development server.
const ocr = {
  name: 'local-ocr',
  configureServer(server) {
    server.middlewares.use('/ocr', (req,res,next) => {
      const lang = ['eng','chi_sim'].find(l => req.url === '/'+l+'.traineddata.gz');
      if (!lang) return next();
      res.setHeader('Content-Type','application/octet-stream');
      res.end(language(lang));
    });
  },
  generateBundle() {
    for (const lang of ['eng','chi_sim']) this.emitFile({type:'asset',fileName:'ocr/'+lang+'.traineddata.gz',source:language(lang)});
    for (const name of ['tesseract.js', 'tesseract.js-core']) {
      this.emitFile({type:'asset',fileName:'ocr/'+name+'-LICENSE.txt',
        source:readFileSync(new URL('./node_modules/'+name+'/LICENSE'+(name==='tesseract.js'?'.md':''),import.meta.url))});
    }
  },
};
function language(lang) {
  return readFileSync(new URL('./node_modules/@tesseract.js-data/'+lang+'/4.0.0_best_int/'+lang+'.traineddata.gz',import.meta.url));
}

export default defineConfig(({ command }) => ({
  // 构建产物由 FastAPI 挂在 /static/ 下提供，开发服务器则直接跑在根路径。
  base: command === 'build' ? '/static/' : '/',
  plugins: [vue(), productNameInDev, ocr],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: { outDir: fileURLToPath(new URL('../web', import.meta.url)), emptyOutDir: true, assetsDir: 'assets' },
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
}));
