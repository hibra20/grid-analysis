import createDOMPurify, { type WindowLike } from 'dompurify';

const SVG_NS = 'http://www.w3.org/2000/svg';
const FRAGMENT = /^#[\w:.-]+$/;
const LOCAL_PAINT = /^url\(\s*(['"]?)(#[\w:.-]+)\1\s*\)$/i;
const RASTER = /^data:image\/(?:png|jpeg|gif|webp);base64,[a-z\d+/=\s]+$/i;

/** Keep static SVG drawings and local paint references without scripts, CSS or external requests. */
export function sanitizeSvg(text: string, target: WindowLike = window): SVGSVGElement | null {
  const document = target.document;
  if (!document) return null;
  const purifier = createDOMPurify(target);
  purifier.addHook('uponSanitizeAttribute', (node, attribute) => {
    const name = attribute.attrName.toLowerCase();
    const value = attribute.attrValue.trim();
    if (name === 'href' || name.endsWith(':href')) {
      attribute.keepAttr = FRAGMENT.test(value) || node.localName === 'image' && RASTER.test(value);
    } else if (/url\s*\(/i.test(value)) {
      attribute.keepAttr = LOCAL_PAINT.test(value);
    }
  });
  const fragment = purifier.sanitize(text, {
    USE_PROFILES: { svg: true, svgFilters: true },
    FORBID_TAGS: ['style', 'a', 'animate', 'set', 'animateMotion', 'animateTransform', 'discard', 'foreignObject'],
    FORBID_ATTR: ['style', 'xml:base'],
    RETURN_DOM_FRAGMENT: true,
  });
  const root = fragment.firstElementChild;
  if (!root || root.localName !== 'svg' || root.namespaceURI !== SVG_NS || fragment.childElementCount !== 1) return null;
  root.removeAttribute('width');
  root.removeAttribute('height');
  root.setAttribute('class', 'ab-map__svg');
  return document.adoptNode(root) as unknown as SVGSVGElement;
}
