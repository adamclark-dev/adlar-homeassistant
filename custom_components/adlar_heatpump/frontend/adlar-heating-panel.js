var e=globalThis,t=e.ShadowRoot&&(e.ShadyCSS===void 0||e.ShadyCSS.nativeShadow)&&`adoptedStyleSheets`in Document.prototype&&`replace`in CSSStyleSheet.prototype,n=Symbol(),r=new WeakMap,i=class{constructor(e,t,r){if(this._$cssResult$=!0,r!==n)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,n=this.t;if(t&&e===void 0){let t=n!==void 0&&n.length===1;t&&(e=r.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),t&&r.set(n,e))}return e}toString(){return this.cssText}},a=e=>new i(typeof e==`string`?e:e+``,void 0,n),o=(e,...t)=>new i(e.length===1?e[0]:t.reduce((t,n,r)=>t+(e=>{if(!0===e._$cssResult$)return e.cssText;if(typeof e==`number`)return e;throw Error(`Value passed to 'css' function must be a 'css' function result: `+e+`. Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.`)})(n)+e[r+1],e[0]),e,n),s=(n,r)=>{if(t)n.adoptedStyleSheets=r.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let t of r){let r=document.createElement(`style`),i=e.litNonce;i!==void 0&&r.setAttribute(`nonce`,i),r.textContent=t.cssText,n.appendChild(r)}},c=t?e=>e:e=>e instanceof CSSStyleSheet?(e=>{let t=``;for(let n of e.cssRules)t+=n.cssText;return a(t)})(e):e,{is:l,defineProperty:u,getOwnPropertyDescriptor:d,getOwnPropertyNames:f,getOwnPropertySymbols:ee,getPrototypeOf:te}=Object,p=globalThis,ne=p.trustedTypes,re=ne?ne.emptyScript:``,ie=p.reactiveElementPolyfillSupport,m=(e,t)=>e,h={toAttribute(e,t){switch(t){case Boolean:e=e?re:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},ae=(e,t)=>!l(e,t),oe={attribute:!0,type:String,converter:h,reflect:!1,useDefault:!1,hasChanged:ae};Symbol.metadata??=Symbol(`metadata`),p.litPropertyMetadata??=new WeakMap;var g=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=oe){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(e,n,t);r!==void 0&&u(this.prototype,e,r)}}static getPropertyDescriptor(e,t,n){let{get:r,set:i}=d(this.prototype,e)??{get(){return this[t]},set(e){this[t]=e}};return{get:r,set(t){let a=r?.call(this);i?.call(this,t),this.requestUpdate(e,a,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??oe}static _$Ei(){if(this.hasOwnProperty(m(`elementProperties`)))return;let e=te(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(m(`finalized`)))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(m(`properties`))){let e=this.properties,t=[...f(e),...ee(e)];for(let n of t)this.createProperty(n,e[n])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[e,n]of t)this.elementProperties.set(e,n)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let n=this._$Eu(e,t);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let e of n)t.unshift(c(e))}else e!==void 0&&t.push(c(e));return t}static _$Eu(e,t){let n=t.attribute;return!1===n?void 0:typeof n==`string`?n:typeof e==`string`?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return s(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),r=this.constructor._$Eu(e,n);if(r!==void 0&&!0===n.reflect){let i=(n.converter?.toAttribute===void 0?h:n.converter).toAttribute(t,n.type);this._$Em=e,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(e,t){let n=this.constructor,r=n._$Eh.get(e);if(r!==void 0&&this._$Em!==r){let e=n.getPropertyOptions(r),i=typeof e.converter==`function`?{fromAttribute:e.converter}:e.converter?.fromAttribute===void 0?h:e.converter;this._$Em=r;let a=i.fromAttribute(t,e.type);this[r]=a??this._$Ej?.get(r)??a,this._$Em=null}}requestUpdate(e,t,n,r=!1,i){if(e!==void 0){let a=this.constructor;if(!1===r&&(i=this[e]),n??=a.getPropertyOptions(e),!((n.hasChanged??ae)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,n))))return;this.C(e,t,n)}!1===this.isUpdatePending&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),!0!==i||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),!0===r&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[e,t]of this._$Ep)this[e]=t;this._$Ep=void 0}let e=this.constructor.elementProperties;if(e.size>0)for(let[t,n]of e){let{wrapped:e}=n,r=this[t];!0!==e||this._$AL.has(t)||r===void 0||this.C(t,void 0,n,r)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(e=>e.hostUpdate?.()),this.update(t)):this._$EM()}catch(t){throw e=!1,this._$EM(),t}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(e){}firstUpdated(e){}};g.elementStyles=[],g.shadowRootOptions={mode:`open`},g[m(`elementProperties`)]=new Map,g[m(`finalized`)]=new Map,ie?.({ReactiveElement:g}),(p.reactiveElementVersions??=[]).push(`2.1.2`);var _=globalThis,se=e=>e,v=_.trustedTypes,ce=v?v.createPolicy(`lit-html`,{createHTML:e=>e}):void 0,y=`$lit$`,b=`lit$${Math.random().toFixed(9).slice(2)}$`,x=`?`+b,le=`<${x}>`,S=document,C=()=>S.createComment(``),w=e=>e===null||typeof e!=`object`&&typeof e!=`function`,T=Array.isArray,ue=e=>T(e)||typeof e?.[Symbol.iterator]==`function`,E=`[ 	
\f\r]`,D=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,de=/-->/g,fe=/>/g,O=RegExp(`>|${E}(?:([^\\s"'>=/]+)(${E}*=${E}*(?:[^ \t\n\f\r"'\`<>=]|("|')|))|$)`,`g`),pe=/'/g,me=/"/g,he=/^(?:script|style|textarea|title)$/i,ge=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),k=ge(1),_e=ge(2),A=Symbol.for(`lit-noChange`),j=Symbol.for(`lit-nothing`),ve=new WeakMap,M=S.createTreeWalker(S,129);function ye(e,t){if(!T(e)||!e.hasOwnProperty(`raw`))throw Error(`invalid template strings array`);return ce===void 0?t:ce.createHTML(t)}var be=(e,t)=>{let n=e.length-1,r=[],i,a=t===2?`<svg>`:t===3?`<math>`:``,o=D;for(let t=0;t<n;t++){let n=e[t],s,c,l=-1,u=0;for(;u<n.length&&(o.lastIndex=u,c=o.exec(n),c!==null);)u=o.lastIndex,o===D?c[1]===`!--`?o=de:c[1]===void 0?c[2]===void 0?c[3]!==void 0&&(o=O):(he.test(c[2])&&(i=RegExp(`</`+c[2],`g`)),o=O):o=fe:o===O?c[0]===`>`?(o=i??D,l=-1):c[1]===void 0?l=-2:(l=o.lastIndex-c[2].length,s=c[1],o=c[3]===void 0?O:c[3]===`"`?me:pe):o===me||o===pe?o=O:o===de||o===fe?o=D:(o=O,i=void 0);let d=o===O&&e[t+1].startsWith(`/>`)?` `:``;a+=o===D?n+le:l>=0?(r.push(s),n.slice(0,l)+y+n.slice(l)+b+d):n+b+(l===-2?t:d)}return[ye(e,a+(e[n]||`<?>`)+(t===2?`</svg>`:t===3?`</math>`:``)),r]},N=class e{constructor({strings:t,_$litType$:n},r){let i;this.parts=[];let a=0,o=0,s=t.length-1,c=this.parts,[l,u]=be(t,n);if(this.el=e.createElement(l,r),M.currentNode=this.el.content,n===2||n===3){let e=this.el.content.firstChild;e.replaceWith(...e.childNodes)}for(;(i=M.nextNode())!==null&&c.length<s;){if(i.nodeType===1){if(i.hasAttributes())for(let e of i.getAttributeNames())if(e.endsWith(y)){let t=u[o++],n=i.getAttribute(e).split(b),r=/([.?@])?(.*)/.exec(t);c.push({type:1,index:a,name:r[2],strings:n,ctor:r[1]===`.`?Se:r[1]===`?`?Ce:r[1]===`@`?we:I}),i.removeAttribute(e)}else e.startsWith(b)&&(c.push({type:6,index:a}),i.removeAttribute(e));if(he.test(i.tagName)){let e=i.textContent.split(b),t=e.length-1;if(t>0){i.textContent=v?v.emptyScript:``;for(let n=0;n<t;n++)i.append(e[n],C()),M.nextNode(),c.push({type:2,index:++a});i.append(e[t],C())}}}else if(i.nodeType===8){if(i.data===x)c.push({type:2,index:a});else{let e=-1;for(;(e=i.data.indexOf(b,e+1))!==-1;)c.push({type:7,index:a}),e+=b.length-1}}a++}}static createElement(e,t){let n=S.createElement(`template`);return n.innerHTML=e,n}};function P(e,t,n=e,r){if(t===A)return t;let i=r===void 0?n._$Cl:n._$Co?.[r],a=w(t)?void 0:t._$litDirective$;return i?.constructor!==a&&(i?._$AO?.(!1),a===void 0?i=void 0:(i=new a(e),i._$AT(e,n,r)),r===void 0?n._$Cl=i:(n._$Co??=[])[r]=i),i!==void 0&&(t=P(e,i._$AS(e,t.values),i,r)),t}var xe=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,r=(e?.creationScope??S).importNode(t,!0);M.currentNode=r;let i=M.nextNode(),a=0,o=0,s=n[0];for(;s!==void 0;){if(a===s.index){let t;s.type===2?t=new F(i,i.nextSibling,this,e):s.type===1?t=new s.ctor(i,s.name,s.strings,this,e):s.type===6&&(t=new Te(i,this,e)),this._$AV.push(t),s=n[++o]}a!==s?.index&&(i=M.nextNode(),a++)}return M.currentNode=S,r}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings===void 0?n._$AI(e[t]):(n._$AI(e,n,t),t+=n.strings.length-2)),t++}},F=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,r){this.type=2,this._$AH=j,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=P(this,e,t),w(e)?e===j||e==null||e===``?(this._$AH!==j&&this._$AR(),this._$AH=j):e!==this._$AH&&e!==A&&this._(e):e._$litType$===void 0?e.nodeType===void 0?ue(e)?this.k(e):this._(e):this.T(e):this.$(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==j&&w(this._$AH)?this._$AA.nextSibling.data=e:this.T(S.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,r=typeof n==`number`?this._$AC(e):(n.el===void 0&&(n.el=N.createElement(ye(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let e=new xe(r,this),n=e.u(this.options);e.p(t),this.T(n),this._$AH=e}}_$AC(e){let t=ve.get(e.strings);return t===void 0&&ve.set(e.strings,t=new N(e)),t}k(t){T(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let a of t)i===n.length?n.push(r=new e(this.O(C()),this.O(C()),this,this.options)):r=n[i],r._$AI(a),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let t=se(e).nextSibling;se(e).remove(),e=t}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},I=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,r,i){this.type=1,this._$AH=j,this._$AN=void 0,this.element=e,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==``||n[1]!==``?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=j}_$AI(e,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)e=P(this,e,t,0),a=!w(e)||e!==this._$AH&&e!==A,a&&(this._$AH=e);else{let r=e,o,s;for(e=i[0],o=0;o<i.length-1;o++)s=P(this,r[n+o],t,o),s===A&&(s=this._$AH[o]),a||=!w(s)||s!==this._$AH[o],s===j?e=j:e!==j&&(e+=(s??``)+i[o+1]),this._$AH[o]=s}a&&!r&&this.j(e)}j(e){e===j?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??``)}},Se=class extends I{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===j?void 0:e}},Ce=class extends I{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==j)}},we=class extends I{constructor(e,t,n,r,i){super(e,t,n,r,i),this.type=5}_$AI(e,t=this){if((e=P(this,e,t,0)??j)===A)return;let n=this._$AH,r=e===j&&n!==j||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,i=e!==j&&(n===j||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH==`function`?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},Te=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){P(this,e)}},Ee={M:y,P:b,A:x,C:1,L:be,R:xe,D:ue,V:P,I:F,H:I,N:Ce,U:we,B:Se,F:Te},De=_.litHtmlPolyfillSupport;De?.(N,F),(_.litHtmlVersions??=[]).push(`3.3.3`);var Oe=(e,t,n)=>{let r=n?.renderBefore??t,i=r._$litPart$;if(i===void 0){let e=n?.renderBefore??null;r._$litPart$=i=new F(t.insertBefore(C(),e),e,void 0,n??{})}return i._$AI(e),i},L=globalThis,R=class extends g{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Oe(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return A}};R._$litElement$=!0,R.finalized=!0,L.litElementHydrateSupport?.({LitElement:R});var ke=L.litElementPolyfillSupport;ke?.({LitElement:R}),(L.litElementVersions??=[]).push(`4.2.2`);var Ae=`M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z`,je=`M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z`,Me=`M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z`,Ne=`M17.66 11.2C17.43 10.9 17.15 10.64 16.89 10.38C16.22 9.78 15.46 9.35 14.82 8.72C13.33 7.26 13 4.85 13.95 3C13 3.23 12.17 3.75 11.46 4.32C8.87 6.4 7.85 10.07 9.07 13.22C9.11 13.32 9.15 13.42 9.15 13.55C9.15 13.77 9 13.97 8.8 14.05C8.57 14.15 8.33 14.09 8.14 13.93C8.08 13.88 8.04 13.83 8 13.76C6.87 12.33 6.69 10.28 7.45 8.64C5.78 10 4.87 12.3 5 14.47C5.06 14.97 5.12 15.47 5.29 15.97C5.43 16.57 5.7 17.17 6 17.7C7.08 19.43 8.95 20.67 10.96 20.92C13.1 21.19 15.39 20.8 17.03 19.32C18.86 17.66 19.5 15 18.56 12.72L18.43 12.46C18.22 12 17.66 11.2 17.66 11.2M14.5 17.5C14.22 17.74 13.76 18 13.4 18.1C12.28 18.5 11.16 17.94 10.5 17.28C11.69 17 12.4 16.12 12.61 15.23C12.78 14.43 12.46 13.77 12.33 13C12.21 12.26 12.23 11.63 12.5 10.94C12.69 11.32 12.89 11.7 13.13 12C13.9 13 15.11 13.44 15.37 14.8C15.41 14.94 15.43 15.08 15.43 15.23C15.46 16.05 15.1 16.95 14.5 17.5H14.5Z`,Pe=`M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z`,Fe=`M19,13H5V11H19V13Z`,Ie=`M20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18,2.9 17.35,2.9 16.96,3.29L15.12,5.12L18.87,8.87M3,17.25V21H6.75L17.81,9.93L14.06,6.18L3,17.25Z`,Le=`M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z`,Re=`M13.13 22.19L11.5 18.36C13.07 17.78 14.54 17 15.9 16.09L13.13 22.19M5.64 12.5L1.81 10.87L7.91 8.1C7 9.46 6.22 10.93 5.64 12.5M21.61 2.39C21.61 2.39 16.66 .269 11 5.93C8.81 8.12 7.5 10.53 6.65 12.64C6.37 13.39 6.56 14.21 7.11 14.77L9.24 16.89C9.79 17.45 10.61 17.63 11.36 17.35C13.5 16.53 15.88 15.19 18.07 13C23.73 7.34 21.61 2.39 21.61 2.39M14.54 9.46C13.76 8.68 13.76 7.41 14.54 6.63S16.59 5.85 17.37 6.63C18.14 7.41 18.15 8.68 17.37 9.46C16.59 10.24 15.32 10.24 14.54 9.46M8.88 16.53L7.47 15.12L8.88 16.53M6.24 22L9.88 18.36C9.54 18.27 9.21 18.12 8.91 17.91L4.83 22H6.24M2 22H3.41L8.18 17.24L6.76 15.83L2 20.59V22M2 19.17L6.09 15.09C5.88 14.79 5.73 14.47 5.64 14.12L2 17.76V19.17Z`,ze=`M8 17.85C8 19.04 7.11 20 6 20S4 19.04 4 17.85C4 16.42 6 14 6 14S8 16.42 8 17.85M16.46 12V10.56L18.46 9.43L20.79 10.05L21.31 8.12L19.54 7.65L20 5.88L18.07 5.36L17.45 7.69L15.45 8.82L13 7.38V5.12L14.71 3.41L13.29 2L12 3.29L10.71 2L9.29 3.41L11 5.12V7.38L8.5 8.82L6.5 7.69L5.92 5.36L4 5.88L4.47 7.65L2.7 8.12L3.22 10.05L5.55 9.43L7.55 10.56V12H2V13H22V12H16.46M9.5 12V10.56L12 9.11L14.5 10.56V12H9.5M20 17.85C20 19.04 19.11 20 18 20S16 19.04 16 17.85C16 16.42 18 14 18 14S20 16.42 20 17.85M14 20.85C14 22.04 13.11 23 12 23S10 22.04 10 20.85C10 19.42 12 17 12 17S14 19.42 14 20.85Z`,Be=`M21 20V2H3V20H1V23H23V20M19 4V11H17V4M5 4H7V11H5M5 20V13H7V20M9 20V4H15V20M17 20V13H19V20Z`,z=`adlar_heatpump/hub`,Ve=async e=>(await e.callWS({type:`${z}/entries`})).entries,He=async(e,t)=>(await e.callWS({type:`${z}/config/get`,entry_id:t})).config,Ue=async(e,t,n)=>(await e.callWS({type:`${z}/settings/save`,entry_id:t,settings:n})).config,We=async(e,t,n)=>(await e.callWS({type:`${z}/enabled/set`,entry_id:t,enabled:n})).config,Ge=async(e,t,n)=>(await e.callWS({type:`${z}/room/save`,entry_id:t,room:n})).room,Ke=async(e,t,n)=>{await e.callWS({type:`${z}/room/delete`,entry_id:t,room_id:n})},qe=async(e,t,n,r)=>{await e.callWS({type:`${z}/room/boost`,entry_id:t,room_id:n,...r===void 0?{}:{minutes:r}})},Je=async(e,t,n,r)=>{await e.callWS({type:`${z}/room/mode`,entry_id:t,room_id:n,mode:r})},Ye=async(e,t,n)=>e.callWS({type:`${z}/area/suggest`,entry_id:t,area_id:n}),Xe=(e,t,n)=>e.connection.subscribeMessage(e=>n(e.status),{type:`${z}/subscribe`,entry_id:t}),B=e=>{if(e&&typeof e==`object`){let t=e;if(t.message)return t.code?`${t.message} (${t.code})`:t.message}return String(e)},V=e=>e??j,H={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},Ze=e=>(...t)=>({_$litDirective$:e,values:t}),Qe=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}},{I:$e}=Ee,et=e=>e.strings===void 0,tt={},nt=(e,t=tt)=>e._$AH=t,U=Ze(class extends Qe{constructor(e){if(super(e),e.type!==H.PROPERTY&&e.type!==H.ATTRIBUTE&&e.type!==H.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!et(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[t]){if(t===A||t===j)return t;let n=e.element,r=e.name;if(e.type===H.PROPERTY){if(t===n[r])return A}else if(e.type===H.BOOLEAN_ATTRIBUTE){if(!!t===n.hasAttribute(r))return A}else if(e.type===H.ATTRIBUTE&&n.getAttribute(r)===t+``)return A;return nt(e),t}}),W=o`
  :host {
    --_fg: var(--primary-text-color, #1f1f1f);
    --_fg2: var(--secondary-text-color, #5f6368);
    --_bg: var(--primary-background-color, #fafafa);
    --_card: var(--ha-card-background, var(--card-background-color, #fff));
    --_divider: var(--divider-color, rgb(0 0 0 / 0.12));
    --_accent: var(--primary-color, #03a9f4);
    --_on-accent: var(--text-primary-color, #fff);
    --_input-bg: var(--input-fill-color, var(--secondary-background-color, #f5f5f5));
    --_input-border: var(--input-outlined-idle-border-color, var(--outline-color, #8a8a8a));
    --_radius: var(--ha-card-border-radius, 12px);
    --_heat: var(--state-climate-heat-color, var(--deep-orange-color, #ff6f22));
    --_warn: var(--warning-color, #ffa600);
    --_error: var(--error-color, #db4437);
    --_ok: var(--success-color, #43a047);
    --_focus: var(--primary-color, #03a9f4);
    color: var(--_fg);
    font-family: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, system-ui, sans-serif));
    line-height: 1.5;
    accent-color: var(--_accent);
  }

  *,
  *::before,
  *::after {
    box-sizing: border-box;
  }

  h1,
  h2,
  h3 {
    margin: 0;
    line-height: 1.25;
    font-weight: 500;
  }

  .icon {
    inline-size: 1.25em;
    block-size: 1.25em;
    fill: currentColor;
    flex: none;
    vertical-align: middle;
  }

  .card {
    background: var(--_card);
    border-radius: var(--_radius);
    border: var(--ha-card-border-width, 1px) solid
      var(--ha-card-border-color, var(--_divider));
    box-shadow: var(--ha-card-box-shadow, none);
    padding: 16px;
  }

  .muted {
    color: var(--_fg2);
  }

  .visually-hidden {
    position: absolute;
    clip-path: inset(50%);
    overflow: hidden;
    inline-size: 1px;
    block-size: 1px;
    margin: -1px;
    padding: 0;
    border: 0;
    white-space: nowrap;
  }

  /* Buttons */
  button {
    font: inherit;
    color: inherit;
    cursor: pointer;
  }

  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.4em;
    min-block-size: 40px;
    padding-block: 0.4em;
    padding-inline: 1em;
    border-radius: 20px;
    border: 1px solid var(--_divider);
    background: transparent;
    color: var(--_accent);
    font-weight: 500;
  }
  .btn:hover {
    background: color-mix(in srgb, var(--_accent) 8%, transparent);
  }
  .btn.primary {
    background: var(--_accent);
    border-color: var(--_accent);
    color: var(--_on-accent);
  }
  .btn.primary:hover {
    background: color-mix(in srgb, var(--_accent) 88%, black);
  }
  .btn.danger {
    color: var(--_error);
    border-color: color-mix(in srgb, var(--_error) 50%, transparent);
  }
  .btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .icon-btn {
    display: inline-grid;
    place-items: center;
    inline-size: 44px;
    block-size: 44px;
    border-radius: 50%;
    border: none;
    background: transparent;
    color: inherit;
    padding: 0;
  }
  .icon-btn:hover {
    background: color-mix(in srgb, currentColor 10%, transparent);
  }
  .icon-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
  .icon-btn .icon {
    inline-size: 24px;
    block-size: 24px;
  }

  :focus-visible {
    outline: 3px solid var(--_focus);
    outline-offset: 2px;
  }

  /* Form controls */
  input:not([type="checkbox"], [type="radio"]),
  select {
    font: inherit;
    font-size: max(1rem, 1em);
    color: var(--_fg);
    background: var(--_input-bg);
    border: 1px solid var(--_input-border);
    border-radius: 8px;
    min-block-size: 44px;
    padding-block: 0.5em;
    padding-inline: 0.75em;
    inline-size: 100%;
  }
  input:focus-visible,
  select:focus-visible {
    outline: 2px solid var(--_focus);
    outline-offset: 1px;
    border-color: var(--_focus);
  }
  input:user-invalid {
    border-color: var(--_error);
  }
  input[type="checkbox"],
  input[type="radio"] {
    inline-size: 1.25rem;
    block-size: 1.25rem;
    margin: 0;
    flex: none;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }
  .field > label,
  .label {
    font-weight: 500;
  }
  .hint {
    color: var(--_fg2);
    font-size: 0.875rem;
  }

  fieldset {
    border: 1px solid var(--_divider);
    border-radius: 8px;
    margin: 0;
    padding: 12px;
    min-inline-size: 0;
  }
  legend {
    font-weight: 500;
    padding-inline: 4px;
  }

  .check {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    min-block-size: 40px;
    cursor: pointer;
  }

  /* Native switch fallback: a checkbox with role="switch". */
  input.switch {
    appearance: none;
    position: relative;
    inline-size: 2.5rem;
    block-size: 1.4rem;
    border-radius: 0.7rem;
    background: var(--switch-unchecked-track-color, var(--_input-border));
    cursor: pointer;
    transition: background-color 150ms;
  }
  input.switch::before {
    content: "";
    position: absolute;
    inset-block-start: 0.15rem;
    inset-inline-start: 0.15rem;
    inline-size: 1.1rem;
    block-size: 1.1rem;
    border-radius: 50%;
    background: var(--switch-unchecked-button-color, #fafafa);
    transition: translate 150ms;
  }
  input.switch:checked {
    background: var(--switch-checked-track-color, var(--_accent));
  }
  input.switch:checked::before {
    background: var(--switch-checked-button-color, #fff);
    translate: 1.1rem 0;
  }
  :host(:dir(rtl)) input.switch:checked::before {
    translate: -1.1rem 0;
  }
  input.switch:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .banner {
    display: flex;
    gap: 0.75rem;
    align-items: flex-start;
    border-radius: 8px;
    padding: 12px;
    background: color-mix(in srgb, var(--_warn) 16%, var(--_card));
    border-inline-start: 4px solid var(--_warn);
  }
  .banner.error {
    background: color-mix(in srgb, var(--_error) 14%, var(--_card));
    border-inline-start-color: var(--_error);
  }
  .banner ul {
    margin: 0;
    padding-inline-start: 1.1rem;
  }

  @media (prefers-reduced-motion: reduce) {
    *,
    *::before {
      transition: none !important;
    }
  }
`,G=(e,t,n={},r={})=>{e.dispatchEvent(new CustomEvent(t,{detail:n,bubbles:r.bubbles??!0,composed:r.composed??!0}))},rt=(e,t=!1)=>{t?history.replaceState(history.state,``,e):history.pushState(null,``,e),G(window,`location-changed`,{replace:t})},K=e=>customElements.get(e)!==void 0,it=e=>{if(e==null||e===``)return null;if(typeof e==`number`)return new Date(e<0xe8d4a51000?e*1e3:e);let t=new Date(e);return Number.isNaN(t.getTime())?null:t},q=e=>e.locale?.language??e.language??navigator.language,J=(e,t,n=1,r=``)=>{if(t==null||!Number.isFinite(t))return`—`;let i=new Intl.NumberFormat(q(e),{minimumFractionDigits:n,maximumFractionDigits:n}).format(t);return r?`${i}${r===`%`?``:`\xA0`}${r}`:i},at=e=>e.config.unit_system?.temperature??`°C`,Y=(e,t)=>J(e,t,1,at(e)),ot=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=J(e,Math.abs(t),1,at(e));return t>0?`+${n}`:t<0?`−${n}`:n},st=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=e.config.currency;try{if(n)return new Intl.NumberFormat(q(e),{style:`currency`,currency:n}).format(t)}catch{}return J(e,t,2)},ct=(e,t)=>t?new Intl.DateTimeFormat(q(e),{timeStyle:`short`}).format(t):`—`,X=(e,t)=>e.states[t]?.attributes.friendly_name??t,Z=(e,t)=>t&&e.areas?.[t]?.name||t||``,lt=(e,t)=>{let n=e.entities?.[t];return n?n.area_id?n.area_id:n.device_id&&e.devices?.[n.device_id]?.area_id||null:null},ut={trv_unavailable:`A radiator valve is unavailable`,sensor_stale:`A temperature sensor has not reported recently`,sensor_unavailable:`A temperature sensor is unavailable`,conflict:`A radiator valve is also controlled by another integration (RoomMind / Better Thermostat)`,no_valve:`No valve position is known for a radiator valve; demand uses the room deficit only`,heat_pump_unavailable:`The heat pump is unavailable`,dhw_only:`The heat pump is in a hot-water-only mode; space heating is not possible`,no_rooms:`No rooms configured yet`,no_temperature:`No temperature is known for this room (sensor and radiator valves unavailable)`,adaptive_control_off:`Adaptive control is off or does not apply its setpoint; the flow adjustment is shown but not applied`,heat_pump_cooling:`The heat pump is cooling; the hub does not switch it`,heat_pump_off:`A room calls for heat but the heat pump was switched off outside the hub; switch it on to heat`},dt=(e,t,n)=>{let r=ut[t.key]??t.key.replaceAll(`_`,` `),i=[];return n&&i.push(n),t.entity_id&&i.push(X(e,t.entity_id)),i.length?`${r}: ${i.join(` · `)}`:r},ft={valve_open:`A valve is fully open and its room is still below target`,valves_throttled:`All calling valves are throttling`,no_demand:`No room is calling for heat`,hold:`Holding`,min_run:`Waiting for minimum run time`,min_off:`Waiting for minimum off time`,deficit:`Following the weighted room deficit`,disabled:`Hub disabled`,off:`Flow control off`},pt=e=>e?ft[e]??e.replaceAll(`_`,` `):`—`,Q=(e,t)=>k`<svg
    class="icon"
    viewBox="0 0 24 24"
    aria-hidden=${t?`false`:`true`}
    role=${V(t?`img`:void 0)}
    aria-label=${V(t)}
    focusable="false"
  >
    ${_e`<path d=${e}></path>`}
  </svg>`,mt=0,ht=e=>`${e}-${++mt}`,gt=[`ha-selector`,`ha-switch`],_t=!1,vt=async()=>{if(!(_t||K(`ha-selector`))){_t=!0;try{await Promise.race([customElements.whenDefined(`partial-panel-resolver`),new Promise((e,t)=>setTimeout(()=>t(Error(`timeout`)),5e3))]);let e=document.createElement(`partial-panel-resolver`);e.hass={panels:[{url_path:`tmp`,component_name:`config`}]},e._updateRoutes?.(),await e.routerOptions?.routes?.tmp?.load?.(),await customElements.whenDefined(`ha-panel-config`),await document.createElement(`ha-panel-config`).routerOptions?.routes?.automation?.load?.()}catch{}}},$=e=>{for(let t of gt)K(t)||customElements.whenDefined(t).then(()=>e.requestUpdate())},yt=e=>K(`ha-switch`)?k`<ha-switch
        id=${e.id}
        .checked=${U(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      ></ha-switch>`:k`<input
        id=${e.id}
        class="switch"
        type="checkbox"
        role="switch"
        .checked=${U(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      />`,bt=class extends R{static{this.properties={hass:{attribute:!1},kind:{},label:{},helper:{},value:{attribute:!1},multiple:{type:Boolean},disabled:{type:Boolean},filters:{attribute:!1},exclude:{attribute:!1},areaId:{attribute:!1},_query:{state:!0}}}constructor(){super(),this._id=ht(`picker`),this.kind=`entity`,this.label=``,this.helper=``,this.value=null,this.multiple=!1,this.disabled=!1,this.filters=[],this.exclude=[],this.areaId=null,this._query=``}connectedCallback(){super.connectedCallback(),K(`ha-selector`)||customElements.whenDefined(`ha-selector`).then(()=>this.requestUpdate())}_emit(e){this.value=e,G(this,`value-changed`,{value:e},{composed:!1})}render(){return K(`ha-selector`)?this._renderHa():this._renderNative()}_selector(){if(this.kind===`area`)return{area:{}};let e=this.filters.flatMap(e=>e.device_class?.length?e.device_class.map(t=>({domain:e.domain,device_class:t})):[{domain:e.domain}]);return{entity:{multiple:this.multiple,filter:e,...this.exclude.length?{exclude_entities:this.exclude}:{}}}}_renderHa(){let e=this.multiple?Array.isArray(this.value)?this.value:[]:this.value;return k`<ha-selector
      .hass=${this.hass}
      .selector=${this._selector()}
      .value=${e??void 0}
      .label=${this.label}
      .helper=${this.helper||void 0}
      .disabled=${this.disabled}
      .required=${!1}
      @value-changed=${e=>{e.stopPropagation();let t=e.detail.value;this.multiple?this._emit(Array.isArray(t)?t:[]):this._emit(typeof t==`string`&&t?t:null)}}
    ></ha-selector>`}_matches(e){let[t]=e.entity_id.split(`.`);return this.exclude.includes(e.entity_id)||this.hass.entities?.[e.entity_id]?.hidden?!1:this.filters.some(n=>n.domain===t&&(!n.device_class?.length||n.device_class.includes(e.attributes.device_class??``))&&(!n.unit||e.attributes.unit_of_measurement===n.unit))}_options(){if(this.kind===`area`)return Object.values(this.hass.areas??{}).map(e=>({value:e.area_id,label:e.name,inArea:!1})).sort((e,t)=>e.label.localeCompare(t.label));let e=new Set(Array.isArray(this.value)?this.value:this.value?[this.value]:[]),t=Object.values(this.hass.states).filter(t=>this._matches(t)||e.has(t.entity_id)).map(e=>({value:e.entity_id,label:X(this.hass,e.entity_id),inArea:!!this.areaId&&lt(this.hass,e.entity_id)===this.areaId}));for(let n of e)this.hass.states[n]||t.push({value:n,label:n,inArea:!1});return t.sort((e,t)=>Number(t.inArea)-Number(e.inArea)||e.label.localeCompare(t.label))}_renderNative(){let e=`${this._id}-help`,t=this._options(),n=this.helper?k`<span id=${e} class="hint">${this.helper}</span>`:j;if(!this.multiple){let r=typeof this.value==`string`?this.value:``;return k`<div class="field">
        <label for=${this._id}>${this.label}</label>
        <select
          id=${this._id}
          ?disabled=${this.disabled}
          aria-describedby=${V(this.helper?e:void 0)}
          @change=${e=>{let t=e.target.value;this._emit(t||null)}}
        >
          <option value="" ?selected=${r===``}>— None —</option>
          ${t.map(e=>k`<option value=${e.value} ?selected=${e.value===r}>
                ${e.label}${e.inArea?` (${Z(this.hass,this.areaId)})`:``}
              </option>`)}
        </select>
        ${n}
      </div>`}let r=new Set(Array.isArray(this.value)?this.value:[]),i=this._query.trim().toLowerCase(),a=t.filter(e=>r.has(e.value)||!i||e.label.toLowerCase().includes(i)||e.value.toLowerCase().includes(i));return a.sort((e,t)=>Number(r.has(t.value))-Number(r.has(e.value))),k`<fieldset
      class="multi"
      ?disabled=${this.disabled}
      aria-describedby=${V(this.helper?e:void 0)}
    >
      <legend>${this.label}</legend>
      ${n}
      ${t.length>8?k`<label class="visually-hidden" for=${`${this._id}-q`}>Filter ${this.label}</label>
            <input
              id=${`${this._id}-q`}
              type="search"
              placeholder="Filter…"
              autocomplete="off"
              spellcheck="false"
              .value=${this._query}
              @input=${e=>this._query=e.target.value}
            />`:j}
      ${a.length===0?k`<p class="hint">No matching entities.</p>`:k`<ul class="options">
            ${a.map((e,n)=>{let i=`${this._id}-${n}`;return k`<li>
                <input
                  id=${i}
                  type="checkbox"
                  .checked=${r.has(e.value)}
                  @change=${n=>{let i=new Set(r);n.target.checked?i.add(e.value):i.delete(e.value),this._emit(t.map(e=>e.value).filter(e=>i.has(e)))}}
                />
                <label for=${i}>
                  ${e.label}
                  <span class="hint">${e.value}${e.inArea?` · in this area`:``}</span>
                </label>
              </li>`})}
          </ul>`}
    </fieldset>`}static{this.styles=[W,o`
      :host {
        display: block;
      }
      fieldset.multi {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .options {
        list-style: none;
        margin: 0;
        padding: 0;
        max-block-size: 16rem;
        overflow-y: auto;
        overscroll-behavior: contain;
      }
      .options li {
        display: flex;
        align-items: center;
        gap: 0.6rem;
        min-block-size: 44px;
        padding-inline: 4px;
        border-radius: 6px;
      }
      .options li:hover {
        background: color-mix(in srgb, var(--_accent) 6%, transparent);
      }
      .options label {
        display: flex;
        flex-direction: column;
        flex: 1;
        min-inline-size: 0;
        padding-block: 6px;
        cursor: pointer;
        overflow-wrap: anywhere;
      }
    `]}};customElements.get(`adlar-picker`)||customElements.define(`adlar-picker`,bt);var xt={comfort:`Comfort`,eco:`Eco`,off:`Off`,boost:`Boost`,window:`Window open`},St=5,Ct=30,wt=.5,Tt=800,Et=class extends R{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_pending:{state:!0},_busy:{state:!0}}}constructor(){super(),this._timers=new Map,this._inflight=new Set,this.status=null,this.isAdmin=!1,this.basePath=``,this._pending={},this._busy={},$(this)}disconnectedCallback(){super.disconnectedCallback();for(let[e,t]of this._timers)clearTimeout(t),this._commitTarget(e);this._timers.clear()}willUpdate(e){if(e.has(`status`)){let e=Object.keys(this._pending).filter(e=>!this._timers.has(e)&&!this._inflight.has(e));e.length&&this._dropPending(e)}}_dropPending(e){let t={...this._pending};for(let n of e)delete t[n];this._pending=t}_error(e){G(this,`hub-error`,{message:B(e)})}async _run(e,t){this._busy={...this._busy,[e]:!0};try{await t()}catch(e){this._error(e)}finally{let{[e]:t,...n}=this._busy;this._busy=n}}_heatPumpState(){let e=this.status?.heat_pump;return e?e.available===!1?`Unavailable`:e.power===!1?`Off`:e.defrost?`Defrosting`:e.compressor_running?`Heating`:e.power?`Idle`:`Unknown`:`Unknown`}_renderHouse(){let e=this.status,t=e?.heat_pump??null,n=e?.flow??null,r=this.config.rooms.find(t=>t.id===e?.demand_room_id)?.name,i=it(n?.next_step_at),a=this._heatPumpState(),o=e?.demand_pct??null;return k`<section class="card house" aria-labelledby="house-title">
      <div class="house-head">
        <div>
          <h2 id="house-title">House</h2>
          <p class="muted hp-state">
            ${t?.defrost?Q(ze):t?.compressor_running?Q(Ne):j}
            Heat pump: <strong>${a}</strong>${t?.mode?k` · ${t.mode}`:j}
          </p>
        </div>
        <div class="master">
          <span id="master-label">Heating hub</span>
          ${yt({id:`master`,checked:this.config.enabled,disabled:!this.isAdmin||this._busy.master,labelledby:`master-label`,onChange:e=>this._run(`master`,async()=>{let t=await We(this.hass,this.entryId,e);G(this,`config-changed`,{config:t})})})}
        </div>
      </div>

      <dl class="stats">
        <div><dt>Flow</dt><dd>${Y(this.hass,t?.flow_temp)}</dd></div>
        <div><dt>Return</dt><dd>${Y(this.hass,t?.return_temp)}</dd></div>
        <div><dt>Outdoor</dt><dd>${Y(this.hass,t?.outdoor_temp)}</dd></div>
        <div>
          <dt>Setpoint</dt>
          <dd>
            ${Y(this.hass,t?.setpoint)}
            ${n?.adjustment_c?k`<span class="muted small">(${ot(this.hass,n.adjustment_c)})</span>`:j}
          </dd>
        </div>
        <div><dt>COP</dt><dd>${J(this.hass,t?.cop,2)}</dd></div>
        <div><dt>Power</dt><dd>${J(this.hass,t?.power_w,0,`W`)}</dd></div>
        <div><dt>Cost today</dt><dd>${st(this.hass,t?.daily_cost)}</dd></div>
        <div>
          <dt>Demand</dt>
          <dd>${J(this.hass,o,0,`%`)}${r?k` <span class="muted small">· ${r}</span>`:j}</dd>
        </div>
      </dl>
      ${this._renderBar(o,`House heat demand`)}
      <p class="flow muted">
        Flow control: ${pt(n?.reason)}${i?k` · next step ${ct(this.hass,i)}`:j}
      </p>
    </section>`}_renderBar(e,t){let n=e===null||!Number.isFinite(e)?null:Math.max(0,Math.min(100,e));return k`<div
      class="bar"
      role="meter"
      aria-label=${t}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow=${V(n??void 0)}
      aria-valuetext=${n===null?`Unknown`:`${Math.round(n)}%`}
    >
      <div class="bar-fill" style="inline-size: ${n??0}%"></div>
    </div>`}_presetKey(e){return e.mode===`comfort`?`comfort_temp`:e.mode===`eco`?`eco_temp`:null}_nudge(e,t){let n=this._presetKey(e);if(!n||!e.id)return;let r=e.id,i=this._pending[r]??e[n],a=Math.min(Ct,Math.max(St,Math.round((i+t)/wt)*wt));this._pending={...this._pending,[r]:a},clearTimeout(this._timers.get(r)),this._timers.set(r,setTimeout(()=>{this._timers.delete(r),this._commitTarget(r)},Tt))}async _commitTarget(e){let t=this._pending[e],n=this.config.rooms.find(t=>t.id===e),r=n&&this._presetKey(n);if(t!==void 0&&n&&r){this._inflight.add(e);try{let e=await Ge(this.hass,this.entryId,{...n,[r]:t});G(this,`room-saved`,{room:e})}catch(t){this._error(t),this._dropPending([e])}finally{this._inflight.delete(e)}}}_renderRoom(e,t){let n=e.id??``,r=`room-${n}`,i=t?.effective_mode??e.mode,a=this._presetKey(e),o=this._pending[n],s=o??t?.target??(a?e[a]:null),c=i===`boost`,l=it(t?.boost_until),u=this.isAdmin&&a!==null,d=t?.name??e.name,f=`${this.basePath}/room/${encodeURIComponent(n)}`;return k`<li class="card room" aria-labelledby=${r}>
      <div class="room-head">
        <h3 id=${r}>${d}</h3>
        <span class="chip mode-${i}">${xt[i]??i}</span>
        <span class="flags">
          ${t?.calling?k`<span class="calling">${Q(Ne,`Calling for heat`)}</span>`:j}
          ${t?.window_open?k`<span class="window">${Q(Be,`Window open`)}</span>`:j}
        </span>
        ${this.isAdmin?k`<a
              class="icon-btn edit"
              href=${f}
              aria-label=${`Edit ${d}`}
              @click=${e=>this._navigateClick(e,f)}
              >${Q(Ie)}</a
            >`:j}
      </div>

      <div class="temps">
        <div class="current">
          <span class="visually-hidden">Current temperature</span>
          <span class="big">${Y(this.hass,t?.temperature)}</span>
        </div>
        <div class="target" role="group" aria-label=${`Target temperature for ${d}`}>
          <button
            class="icon-btn"
            type="button"
            aria-label="Lower target"
            ?disabled=${!u||(s??St)<=St}
            @click=${()=>this._nudge(e,-.5)}
          >
            ${Q(Fe)}
          </button>
          <output aria-live="polite" class=${o===void 0?``:`pending`}>
            <span class="visually-hidden">Target</span>
            ${i===`off`||i===`window`?`Off`:Y(this.hass,s)}
          </output>
          <button
            class="icon-btn"
            type="button"
            aria-label="Raise target"
            ?disabled=${!u||(s??Ct)>=Ct}
            @click=${()=>this._nudge(e,wt)}
          >
            ${Q(Le)}
          </button>
        </div>
      </div>

      ${this._renderBar(t?.valve_pct??null,`Valve opening in ${d}`)}
      <p class="muted small valve-text">
        Valve ${J(this.hass,t?.valve_pct,0,`%`)}
        ${t?.deficit?k` · ${J(this.hass,t.deficit,1,`K`)} below target`:j}
      </p>

      <div class="room-actions">
        <fieldset class="modes" ?disabled=${!this.isAdmin||this._busy[`mode-${n}`]}>
          <legend class="visually-hidden">Mode for ${d}</legend>
          ${[`comfort`,`eco`,`off`].map(t=>k`<label class="seg">
              <input
                type="radio"
                name=${`mode-${n}`}
                value=${t}
                .checked=${U(e.mode===t)}
                @change=${()=>this._run(`mode-${n}`,async()=>{await Je(this.hass,this.entryId,n,t),G(this,`room-saved`,{room:{...e,mode:t}})})}
              />
              <span>${xt[t]}</span>
            </label>`)}
        </fieldset>
        <button
          class="btn boost"
          type="button"
          aria-pressed=${c?`true`:`false`}
          ?disabled=${!this.isAdmin||this._busy[`boost-${n}`]||e.mode===`off`}
          @click=${()=>this._run(`boost-${n}`,()=>qe(this.hass,this.entryId,n,c?0:void 0))}
        >
          ${Q(Re)}
          ${c?k`Boost${l?k` until ${ct(this.hass,l)}`:j}`:`Boost`}
        </button>
      </div>
    </li>`}_navigateClick(e,t){e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),G(this,`hub-navigate`,{path:t}))}_renderWarnings(){let e=this.status?.warnings??[];if(!e.length)return j;let t=e=>this.config.rooms.find(t=>t.id===e)?.name;return k`<section class="banner" aria-labelledby="warn-title">
      <div>
        <h2 id="warn-title" class="banner-title">
          ${e.length===1?`1 warning`:`${e.length} warnings`}
        </h2>
        <ul>
          ${e.map(e=>k`<li>${dt(this.hass,e,t(e.room_id))}</li>`)}
        </ul>
      </div>
    </section>`}render(){let e=new Map((this.status?.rooms??[]).map(e=>[e.id,e])),t=`${this.basePath}/room/new`;return k`
      ${this._renderWarnings()}
      ${this.config.enabled?j:k`<p class="banner" role="note">
            The heating hub is off: rooms and the heat pump are not being controlled.
          </p>`}
      ${this._renderHouse()}
      <div class="rooms-head">
        <h2 id="rooms-title">Rooms</h2>
        ${this.isAdmin?k`<a
              class="btn primary"
              href=${t}
              @click=${e=>this._navigateClick(e,t)}
              >${Q(Le)} Add room</a
            >`:j}
      </div>
      ${this.config.rooms.length?k`<ul class="rooms" aria-labelledby="rooms-title">
            ${this.config.rooms.map(t=>this._renderRoom(t,e.get(t.id??``)))}
          </ul>`:k`<div class="card empty">
            <p>No rooms yet.</p>
            <p class="muted">
              Add a room, pick its Home Assistant area and the radiator valves (TRVs) in it. The hub
              then controls those valves and steers the heat pump's flow temperature from the
              rooms' real demand.
            </p>
          </div>`}
    `}static{this.styles=[W,o`
      :host {
        display: flex;
        flex-direction: column;
        gap: 16px;
        container-type: inline-size;
      }
      .small {
        font-size: 0.875rem;
      }
      .banner-title {
        font-size: 1rem;
      }
      .house-head {
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: flex-start;
        gap: 12px;
      }
      .house h2 {
        font-size: 1.25rem;
      }
      .hp-state {
        margin: 4px 0 0;
        display: flex;
        align-items: center;
        gap: 4px;
      }
      .hp-state .icon {
        color: var(--_heat);
      }
      .master {
        display: flex;
        align-items: center;
        gap: 12px;
        min-block-size: 44px;
        font-weight: 500;
      }
      .stats {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        margin: 16px 0 12px;
      }
      @container (min-width: 520px) {
        .stats {
          grid-template-columns: repeat(4, minmax(0, 1fr));
        }
      }
      .stats div {
        min-inline-size: 0;
      }
      .stats dt {
        color: var(--_fg2);
        font-size: 0.875rem;
      }
      .stats dd {
        margin: 0;
        font-size: 1.125rem;
        font-variant-numeric: tabular-nums;
      }
      .flow {
        margin: 8px 0 0;
        font-size: 0.875rem;
      }
      .bar {
        block-size: 8px;
        border-radius: 4px;
        background: color-mix(in srgb, var(--_fg2) 20%, transparent);
        overflow: hidden;
      }
      .bar-fill {
        block-size: 100%;
        background: var(--_heat);
        border-radius: inherit;
        transition: inline-size 300ms ease;
      }
      .rooms-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .rooms-head h2 {
        font-size: 1.25rem;
      }
      a.btn {
        text-decoration: none;
      }
      .rooms {
        list-style: none;
        margin: 0;
        padding: 0;
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(min(100%, 290px), 1fr));
        gap: 16px;
      }
      .room {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .room-head {
        display: flex;
        align-items: center;
        gap: 8px;
        min-block-size: 44px;
      }
      .room-head h3 {
        font-size: 1.125rem;
        overflow-wrap: anywhere;
      }
      .flags {
        display: inline-flex;
        gap: 4px;
        margin-inline-end: auto;
      }
      .calling {
        color: var(--_heat);
      }
      .window {
        color: var(--state-icon-color, var(--_accent));
      }
      .edit {
        color: var(--_fg2);
        margin-inline-start: auto;
      }
      .flags + .edit {
        margin-inline-start: 0;
      }
      .chip {
        font-size: 0.75rem;
        font-weight: 500;
        padding: 2px 8px;
        border-radius: 999px;
        background: color-mix(in srgb, var(--_fg2) 14%, transparent);
        white-space: nowrap;
      }
      .chip.mode-comfort {
        background: color-mix(in srgb, var(--_heat) 18%, transparent);
      }
      .chip.mode-eco {
        background: color-mix(in srgb, var(--_ok) 18%, transparent);
      }
      .chip.mode-boost {
        background: var(--_heat);
        color: #fff;
      }
      .chip.mode-window {
        background: color-mix(in srgb, var(--_accent) 18%, transparent);
      }
      .temps {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .big {
        font-size: 2rem;
        font-weight: 400;
        font-variant-numeric: tabular-nums;
      }
      .target {
        display: flex;
        align-items: center;
        gap: 2px;
      }
      .target output {
        min-inline-size: 5.5ch;
        text-align: center;
        font-variant-numeric: tabular-nums;
        font-weight: 500;
      }
      .target output.pending {
        color: var(--_accent);
      }
      .valve-text {
        margin: 0;
      }
      .room-actions {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
        margin-block-start: auto;
      }
      .modes {
        display: inline-flex;
        border: 1px solid var(--_divider);
        border-radius: 20px;
        padding: 0;
        overflow: hidden;
      }
      .seg {
        position: relative;
        display: inline-grid;
        place-items: center;
      }
      .seg input {
        position: absolute;
        inset: 0;
        inline-size: 100%;
        block-size: 100%;
        opacity: 0;
        margin: 0;
        cursor: pointer;
      }
      .seg span {
        padding: 0.45em 0.9em;
        min-block-size: 40px;
        display: inline-flex;
        align-items: center;
        font-size: 0.875rem;
      }
      .seg + .seg span {
        border-inline-start: 1px solid var(--_divider);
      }
      .seg input:checked + span {
        background: var(--_accent);
        color: var(--_on-accent);
      }
      .seg input:focus-visible + span {
        outline: 3px solid var(--_focus);
        outline-offset: -3px;
      }
      .modes:disabled .seg input {
        cursor: not-allowed;
      }
      .modes:disabled {
        opacity: 0.6;
      }
      .boost[aria-pressed="true"] {
        background: var(--_heat);
        border-color: var(--_heat);
        color: #fff;
      }
      .empty p {
        margin: 0 0 8px;
      }
    `]}};customElements.get(`adlar-hub-overview`)||customElements.define(`adlar-hub-overview`,Et);var Dt=[{domain:`climate`}],Ot=[{domain:`sensor`,device_class:[`temperature`]}],kt=[{domain:`binary_sensor`,device_class:[`window`,`door`,`opening`]}],At=[{domain:`number`,unit:`%`},{domain:`sensor`,unit:`%`}],jt=()=>({name:``,area_id:null,trvs:[],temperature_sensor:null,valve_entities:{},window_sensors:[],comfort_temp:21,eco_temp:18,mode:`comfort`,weight:1,trv_compensation:!0}),Mt=class extends R{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},roomId:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_room:{state:!0},_saving:{state:!0},_message:{state:!0},_notFound:{state:!0}}}constructor(){super(),this._loadedFor=void 0,this._suggestSeq=0,this.status=null,this.roomId=null,this.isAdmin=!1,this.basePath=``,this._room=jt(),this._saving=!1,this._message=``,this._notFound=!1,$(this)}willUpdate(e){if((e.has(`roomId`)||e.has(`config`))&&this._loadedFor!==this.roomId){if(this.roomId===null)this._room=jt(),this._notFound=!1,this._loadedFor=null;else if(this.config){let e=this.config.rooms.find(e=>e.id===this.roomId);this._notFound=!e,e&&(this._room=structuredClone(e)),this._loadedFor=this.roomId}this._message=``}}get _isNew(){return this.roomId===null}_patch(e){this._room={...this._room,...e}}_ownClimates(){return Object.values(this.hass.entities??{}).filter(e=>e.platform===`adlar_heatpump`&&e.entity_id.startsWith(`climate.`)).map(e=>e.entity_id)}async _areaChanged(e){if(this._patch({area_id:e}),!e)return;let t=++this._suggestSeq;try{let n=await Ye(this.hass,this.entryId,e);if(t!==this._suggestSeq)return;let r=this._room,i={},a=[];r.name.trim()||(i.name=Z(this.hass,e)),!r.trvs.length&&n.trvs.length&&(i.trvs=n.trvs,a.push(`${n.trvs.length} radiator valve${n.trvs.length>1?`s`:``}`)),!r.temperature_sensor&&n.temperature_sensors.length&&(i.temperature_sensor=n.temperature_sensors[0]??null,a.push(`a temperature sensor`)),!r.window_sensors.length&&n.window_sensors.length&&(i.window_sensors=n.window_sensors,a.push(`${n.window_sensors.length} window sensor${n.window_sensors.length>1?`s`:``}`)),!Object.keys(r.valve_entities).length&&Object.keys(n.valve_entities).length&&(i.valve_entities=n.valve_entities,a.push(`valve position entities`)),this._patch(i),this._message=a.length?`Filled in ${a.join(`, `)} from ${Z(this.hass,e)}. Check them before saving.`:`No new devices found in ${Z(this.hass,e)}.`}catch(e){G(this,`hub-error`,{message:B(e)})}}_setTrvs(e){let t=Object.fromEntries(Object.entries(this._room.valve_entities).filter(([t])=>e.includes(t)));this._patch({trvs:e,valve_entities:t})}_setValve(e,t){let n={...this._room.valve_entities};t?n[e]=t:delete n[e],this._patch({valve_entities:n})}_back(){G(this,`hub-navigate`,{path:this.basePath||`/`})}async _submit(e){e.preventDefault();let t=e.target;if(t.querySelector(`#eco`)?.setCustomValidity(this._room.eco_temp>this._room.comfort_temp?`Eco temperature should not be higher than the comfort temperature.`:``),!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e={...this._room,name:this._room.name.trim()};this._isNew&&delete e.id;let t=await Ge(this.hass,this.entryId,e);G(this,`room-saved`,{room:t}),this._back()}catch(e){G(this,`hub-error`,{message:B(e)})}finally{this._saving=!1}}}_openDelete(){this.renderRoot.querySelector(`#confirm-delete`)?.showModal()}async _onDialogClose(e){let t=e.target,n=t.returnValue;if(t.returnValue=``,n===`delete`&&this.roomId){this._saving=!0;try{await Ke(this.hass,this.entryId,this.roomId),G(this,`room-deleted`,{roomId:this.roomId}),this._back()}catch(e){G(this,`hub-error`,{message:B(e)})}finally{this._saving=!1}}}_renderTrvConflicts(){let e=(this.status?.rooms.find(e=>e.id===this.roomId)?.trvs??[]).filter(e=>e.conflict);return e.length?k`<div class="banner" role="note">
      <ul>
        ${e.map(e=>k`<li>
              ${e.name||X(this.hass,e.entity_id)} is also controlled by
              ${e.conflict}. Let only one integration control a radiator valve.
            </li>`)}
      </ul>
    </div>`:j}_renderNumber(e,t,n,r,i){return k`<div class="field">
      <label for=${e}>${t} <span class="muted">(${r.unit})</span></label>
      <input
        id=${e}
        type="number"
        inputmode="decimal"
        required
        min=${r.min}
        max=${r.max}
        step=${r.step}
        .value=${String(n)}
        aria-describedby=${r.help?`${e}-help`:j}
        @input=${e=>{let t=e.target;t.setCustomValidity(``),t.value!==``&&!Number.isNaN(t.valueAsNumber)&&i(t.valueAsNumber)}}
      />
      ${r.help?k`<span id=${`${e}-help`} class="hint">${r.help}</span>`:j}
    </div>`}render(){let e=k`<div class="head">
      <button class="icon-btn" type="button" aria-label="Back to overview" @click=${this._back}>
        ${Q(Ae)}
      </button>
      <h2 id="editor-title">${this._isNew?`Add room`:`Edit ${this._room.name||`room`}`}</h2>
    </div>`;if(this._notFound)return k`<div class="card">
        ${e}
        <p>This room no longer exists.</p>
      </div>`;let t=this._room,n=!this.isAdmin||this._saving,r=this.hass.config.unit_system?.temperature??`°C`;return k`<form class="card" aria-labelledby="editor-title" novalidate @submit=${this._submit}>
        ${e}
        ${this.isAdmin?j:k`<p class="banner" role="note">Only administrators can change rooms.</p>`}
        ${this._renderTrvConflicts()}

        <fieldset class="plain" ?disabled=${n}>
          <div class="grid">
            <div class="field">
              <label for="name">Name <span aria-hidden="true">*</span></label>
              <input
                id="name"
                name="name"
                type="text"
                required
                maxlength="50"
                autocomplete="off"
                .value=${t.name}
                @input=${e=>this._patch({name:e.target.value})}
              />
            </div>
            <adlar-picker
              kind="area"
              label="Area"
              helper="Choosing an area fills in its radiator valves and sensors."
              .hass=${this.hass}
              .value=${t.area_id}
              ?disabled=${n}
              @value-changed=${e=>this._areaChanged(e.detail.value)}
            ></adlar-picker>
          </div>
          <p class="muted" role="status">${this._message}</p>

          <adlar-picker
            kind="entity"
            label="Radiator valves (TRVs)"
            helper="Climate entities of the thermostatic radiator valves in this room."
            multiple
            .hass=${this.hass}
            .value=${t.trvs}
            .filters=${Dt}
            .exclude=${this._ownClimates()}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._setTrvs(e.detail.value)}
          ></adlar-picker>

          <adlar-picker
            kind="entity"
            label="Room temperature sensor"
            helper="Leave empty to use the average of the valves' own temperatures."
            .hass=${this.hass}
            .value=${t.temperature_sensor}
            .filters=${Ot}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._patch({temperature_sensor:e.detail.value})}
          ></adlar-picker>

          <adlar-picker
            kind="entity"
            label="Window and door sensors"
            helper="Heating pauses in this room while one of these is open."
            multiple
            .hass=${this.hass}
            .value=${t.window_sensors}
            .filters=${kt}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._patch({window_sensors:e.detail.value})}
          ></adlar-picker>

          ${t.trvs.length?k`<details ?open=${Object.keys(t.valve_entities).length>0}>
                <summary>Valve position overrides (${Object.keys(t.valve_entities).length})</summary>
                <p class="hint">
                  The valve opening is detected automatically from the TRV (for example Zigbee2MQTT
                  or ZHA "pi_heating_demand" / "position"). Pick an entity only if detection fails.
                </p>
                ${t.trvs.map(e=>k`<adlar-picker
                    kind="entity"
                    label=${`Valve % for ${X(this.hass,e)}`}
                    .hass=${this.hass}
                    .value=${t.valve_entities[e]??null}
                    .filters=${At}
                    .areaId=${t.area_id}
                    ?disabled=${n}
                    @value-changed=${t=>this._setValve(e,t.detail.value)}
                  ></adlar-picker>`)}
              </details>`:j}

          <fieldset>
            <legend>Temperatures</legend>
            <div class="grid three">
              ${this._renderNumber(`comfort`,`Comfort`,t.comfort_temp,{min:5,max:30,step:.5,unit:r},e=>this._patch({comfort_temp:e}))}
              ${this._renderNumber(`eco`,`Eco`,t.eco_temp,{min:5,max:30,step:.5,unit:r},e=>this._patch({eco_temp:e}))}
              ${this._renderNumber(`weight`,`Weight`,t.weight,{min:.1,max:5,step:.1,unit:`×`,help:`How much this room counts in the house demand and average.`},e=>this._patch({weight:e}))}
            </div>
          </fieldset>

          <div class="switch-row">
            <div>
              <span id="comp-label" class="label">Sensor compensation</span>
              <p id="comp-help" class="hint">
                Offsets each valve's setpoint by the difference between its own reading and the room
                sensor, so the room (not the radiator) reaches the target.
              </p>
            </div>
            ${yt({id:`compensation`,checked:t.trv_compensation,disabled:n,labelledby:`comp-label`,onChange:e=>this._patch({trv_compensation:e})})}
          </div>
        </fieldset>

        <div class="actions">
          ${!this._isNew&&this.isAdmin?k`<button class="btn danger" type="button" ?disabled=${this._saving} @click=${this._openDelete}>
                ${Q(Me)} Delete room
              </button>`:j}
          <span class="spacer"></span>
          <button class="btn" type="button" @click=${this._back}>Cancel</button>
          <button class="btn primary" type="submit" ?disabled=${n}>
            ${this._saving?`Saving…`:this._isNew?`Add room`:`Save room`}
          </button>
        </div>
      </form>

      <dialog id="confirm-delete" aria-labelledby="del-title" aria-describedby="del-desc" @close=${this._onDialogClose}>
        <form method="dialog">
          <h1 id="del-title">Delete ${t.name||`this room`}?</h1>
          <p id="del-desc">
            The room, its entities and its device are removed. The radiator valves themselves are not
            changed.
          </p>
          <div class="actions">
            <button class="btn" value="cancel" autofocus>Cancel</button>
            <button class="btn danger" value="delete">Delete</button>
          </div>
        </form>
      </dialog>`}static{this.styles=[W,o`
      :host {
        display: block;
        container-type: inline-size;
      }
      form.card {
        display: flex;
        flex-direction: column;
        gap: 16px;
        max-inline-size: 960px;
      }
      .head {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-inline-start: -8px;
      }
      .head h2 {
        font-size: 1.25rem;
        overflow-wrap: anywhere;
      }
      fieldset.plain {
        border: none;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }
      fieldset.plain > p[role="status"]:empty {
        display: none;
      }
      fieldset.plain > p {
        margin: 0;
      }
      .grid {
        display: grid;
        gap: 16px;
        grid-template-columns: minmax(0, 1fr);
      }
      @container (min-width: 600px) {
        .grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .grid.three {
          grid-template-columns: repeat(3, minmax(0, 1fr));
        }
      }
      details {
        border: 1px solid var(--_divider);
        border-radius: 8px;
        padding: 12px;
      }
      details > * + * {
        margin-block-start: 12px;
      }
      summary {
        cursor: pointer;
        font-weight: 500;
        min-block-size: 32px;
        display: list-item;
      }
      .switch-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 16px;
      }
      .switch-row p {
        margin: 0;
      }
      .actions {
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .spacer {
        flex: 1;
      }
      dialog {
        color: var(--_fg);
        background: var(--_card);
        border: none;
        border-radius: var(--_radius);
        padding: 24px;
        max-inline-size: min(28rem, calc(100vw - 32px));
      }
      dialog:modal {
        overscroll-behavior: contain;
      }
      dialog::backdrop {
        background: rgb(0 0 0 / 0.45);
        overflow: hidden;
        overscroll-behavior: contain;
      }
      dialog h1 {
        font-size: 1.25rem;
      }
      dialog .actions {
        justify-content: flex-end;
      }
    `]}};customElements.get(`adlar-room-editor`)||customElements.define(`adlar-room-editor`,Mt);var Nt=[{value:`valve_led`,label:`Valve-led`,help:`Raises the flow temperature when the most-open valve is fully open and its room is still cold; lowers it when all valves throttle. Needs valve position from the TRVs.`},{value:`deficit`,label:`Room deficit`,help:`Uses how far the rooms are below target (weighted) with the existing adaptive control. For TRVs that do not report a valve position.`},{value:`off`,label:`Off`,help:`The hub only drives the radiator valves; the heat pump setpoint is left alone.`}],Pt=[{title:`Flow temperature`,fields:[{key:`valve_target_pct`,label:`Valve target`,unit:`%`,min:30,max:100,step:1,help:`Aim to keep the most-open calling valve around this opening.`},{key:`flow_step_c`,label:`Flow step`,unit:`°C`,min:.1,max:5,step:.1,help:`Largest setpoint change per control step.`},{key:`control_interval_min`,label:`Control interval`,unit:`min`,min:1,max:60,step:1,help:`How often the flow temperature is re-evaluated.`}]},{title:`Heat pump protection`,fields:[{key:`min_run_min`,label:`Minimum run time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating off sooner than this after it started.`},{key:`min_off_min`,label:`Minimum off time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating back on sooner than this after it stopped.`}]},{title:`Windows`,fields:[{key:`window_open_delay_s`,label:`Window open delay`,unit:`s`,min:0,max:3600,step:1,help:`A window must stay open this long before the room's valves close.`},{key:`window_close_delay_s`,label:`Window close delay`,unit:`s`,min:0,max:3600,step:1,help:`Wait this long after the window closes before heating resumes.`}]},{title:`Boost`,fields:[{key:`boost_minutes`,label:`Boost length`,unit:`min`,min:5,max:480,step:5,help:`How long the Boost button lasts.`},{key:`boost_delta_c`,label:`Boost increase`,unit:`°C`,min:.5,max:5,step:.5,help:`Added to the room's target during a boost.`}]}],Ft=class extends R{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},isAdmin:{attribute:!1},_draft:{state:!0},_saving:{state:!0},_message:{state:!0}}}constructor(){super(),this.isAdmin=!1,this._draft=null,this._saving=!1,this._message=``}get _settings(){return this._draft??this.config.settings}_set(e,t){this._draft={...this._settings,[e]:t},this._message=``}async _submit(e){e.preventDefault();let t=e.target;if(!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e=await Ue(this.hass,this.entryId,this._settings);this._draft=null,this._message=`Settings saved.`,G(this,`config-changed`,{config:e})}catch(e){G(this,`hub-error`,{message:B(e)})}finally{this._saving=!1}}}_renderNumber(e){let t=`s-${e.key}`;return k`<div class="field">
      <label for=${t}>${e.label} <span class="muted">(${e.unit})</span></label>
      <input
        id=${t}
        name=${e.key}
        type="number"
        inputmode="decimal"
        required
        min=${e.min}
        max=${e.max}
        step=${e.step}
        .value=${String(this._settings[e.key])}
        aria-describedby=${`${t}-help`}
        @input=${t=>{let n=t.target;n.value!==``&&!Number.isNaN(n.valueAsNumber)&&this._set(e.key,n.valueAsNumber)}}
      />
      <span id=${`${t}-help`} class="hint">${e.help}</span>
    </div>`}render(){let e=this._settings;return k`<form class="card" aria-labelledby="settings-title" @submit=${this._submit} novalidate>
      <h2 id="settings-title">Settings</h2>
      ${this.isAdmin?j:k`<p class="banner" role="note">Only administrators can change these settings.</p>`}
      <fieldset class="plain" ?disabled=${!this.isAdmin||this._saving}>
        <fieldset>
          <legend>Flow control</legend>
          ${Nt.map(t=>k`<div class="radio">
              <input
                id=${`fc-${t.value}`}
                type="radio"
                name="flow_control"
                value=${t.value}
                .checked=${e.flow_control===t.value}
                aria-describedby=${`fc-${t.value}-help`}
                @change=${()=>this._set(`flow_control`,t.value)}
              />
              <div>
                <label for=${`fc-${t.value}`}>${t.label}</label>
                <p id=${`fc-${t.value}-help`} class="hint">${t.help}</p>
              </div>
            </div>`)}
        </fieldset>

        ${Pt.map(e=>k`<fieldset>
            <legend>${e.title}</legend>
            <div class="grid">${e.fields.map(e=>this._renderNumber(e))}</div>
          </fieldset>`)}
      </fieldset>
      <div class="actions">
        <p role="status" class="muted">${this._message}</p>
        ${this._draft?k`<button class="btn" type="button" @click=${()=>this._draft=null}>
              Discard changes
            </button>`:j}
        <button class="btn primary" type="submit" ?disabled=${!this.isAdmin||this._saving}>
          ${this._saving?`Saving…`:`Save settings`}
        </button>
      </div>
    </form>`}static{this.styles=[W,o`
      :host {
        display: block;
        container-type: inline-size;
      }
      form {
        display: flex;
        flex-direction: column;
        gap: 16px;
        max-inline-size: 960px;
      }
      h2 {
        font-size: 1.25rem;
      }
      fieldset.plain {
        border: none;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }
      .radio {
        display: flex;
        gap: 0.75rem;
        align-items: flex-start;
        padding-block: 6px;
      }
      .radio input {
        margin-block-start: 0.2rem;
      }
      .radio label {
        font-weight: 500;
        cursor: pointer;
      }
      .radio p {
        margin: 0;
      }
      .grid {
        display: grid;
        gap: 16px;
        grid-template-columns: minmax(0, 1fr);
      }
      @container (min-width: 600px) {
        .grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }
      }
      .actions {
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .actions p {
        margin: 0;
        margin-inline-end: auto;
      }
    `]}};customElements.get(`adlar-hub-settings`)||customElements.define(`adlar-hub-settings`,Ft);var It=`adlar-heating-panel:entry`,Lt=()=>{try{return localStorage.getItem(It)}catch{return null}},Rt=e=>{try{localStorage.setItem(It,e)}catch{}},zt=class extends R{static{this.properties={hass:{attribute:!1},narrow:{type:Boolean},route:{attribute:!1},panel:{attribute:!1},_entries:{state:!0},_entryId:{state:!0},_config:{state:!0},_status:{state:!0},_error:{state:!0},_loadError:{state:!0},_localPath:{state:!0}}}constructor(){super(),this._unsub=null,this._subscribedEntry=null,this._entriesRequested=!1,this.narrow=!1,this._entries=null,this._entryId=null,this._config=null,this._status=null,this._error=``,this._loadError=``,this._localPath=``,$(this)}connectedCallback(){super.connectedCallback(),vt(),this.hass&&this._entryId&&this._subscribe()}disconnectedCallback(){super.disconnectedCallback(),this._unsubscribe()}willUpdate(e){e.has(`hass`)&&this.hass&&!this._entriesRequested&&(this._entriesRequested=!0,this._loadEntries())}async _loadEntries(){try{let e=await Ve(this.hass);this._entries=e;let t=Lt(),n=e.find(e=>e.entry_id===t)??e[0];n&&await this._selectEntry(n.entry_id)}catch(e){this._loadError=B(e),this._entries=[]}}async _selectEntry(e){this._entryId=e,this._config=null,this._status=null,this._loadError=``,Rt(e),this._subscribe();try{let t=await He(this.hass,e);this._entryId===e&&(this._config=t)}catch(t){this._entryId===e&&(this._loadError=B(t))}}_subscribe(){let e=this._entryId;if(!e||!this.hass||this._unsub&&this._subscribedEntry===e)return;this._unsubscribe(),this._subscribedEntry=e;let t=Xe(this.hass,e,t=>{this._subscribedEntry===e&&(this._status=t)});this._unsub=t,t.catch(e=>{this._unsub===t&&(this._unsub=null,this._subscribedEntry=null,this._error=`Live status unavailable: ${B(e)}`)})}_unsubscribe(){let e=this._unsub;this._unsub=null,this._subscribedEntry=null,e&&e.then(e=>e()).catch(()=>void 0)}_onRoomSaved(e){if(!this._config||!e.id)return;let t=this._config.rooms.some(t=>t.id===e.id)?this._config.rooms.map(t=>t.id===e.id?e:t):[...this._config.rooms,e];this._config={...this._config,rooms:t}}_onRoomDeleted(e){this._config&&={...this._config,rooms:this._config.rooms.filter(t=>t.id!==e)}}get _basePath(){return this.route?.prefix??``}get _path(){return this.route?this.route.path:this._localPath}_view(){let e=this._path.split(`/`).filter(Boolean);if(e[0]===`settings`)return{name:`settings`};if(e[0]===`room`){let t=e[1]?decodeURIComponent(e[1]):`new`;return{name:`room`,roomId:t===`new`?null:t}}return{name:`overview`}}_go(e){this.route?rt(e):this._localPath=e.slice(this._basePath.length),this.updateComplete.then(()=>this.renderRoot.querySelector(`main`)?.focus({preventScroll:!1}))}_linkClick(e,t){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this._go(t))}_renderMenuButton(){return this.narrow?K(`ha-menu-button`)?k`<ha-menu-button .hass=${this.hass} .narrow=${this.narrow}></ha-menu-button>`:k`<button
      class="icon-btn"
      type="button"
      aria-label="Open sidebar"
      @click=${()=>G(this,`hass-toggle-menu`)}
    >
      ${Q(Pe)}
    </button>`:j}_renderHeader(e){let t=this._basePath,n=[{href:t||`/`,label:`Overview`,current:e.name!==`settings`},{href:`${t}/settings`,label:`Settings`,current:e.name===`settings`}],r=this._entries??[];return k`<header class="toolbar">
      ${this._renderMenuButton()}
      <h1 class="title">Heating</h1>
      ${r.length>1?k`<label class="visually-hidden" for="entry">Heat pump</label>
            <select
              id="entry"
              class="entry"
              @change=${e=>this._selectEntry(e.target.value)}
            >
              ${r.map(e=>k`<option value=${e.entry_id} ?selected=${e.entry_id===this._entryId}>
                    ${e.title}
                  </option>`)}
            </select>`:j}
      <nav aria-label="Heating panel">
        ${n.map(e=>k`<a
            href=${e.href}
            aria-current=${e.current?`page`:`false`}
            @click=${t=>this._linkClick(t,e.href)}
            >${e.label}</a
          >`)}
      </nav>
    </header>`}_renderBody(e){if(this._entries===null||this._entryId&&!this._config&&!this._loadError)return k`<p class="center muted" role="status">Loading…</p>`;if(this._loadError)return k`<div class="banner error" role="alert">
        <div>
          <p><strong>The heating hub could not be loaded.</strong></p>
          <p>${this._loadError}</p>
        </div>
      </div>`;if(!this._entryId||!this._config)return k`<div class="card">
        <h2>No heating hub</h2>
        <p class="muted">
          The heating hub is available for Adlar Aurora heat pumps with space heating. Add an Aurora
          with the Adlar Heat Pump integration to get started.
        </p>
      </div>`;let t=this.hass.user?.is_admin??!1;switch(e.name){case`settings`:return k`<adlar-hub-settings
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .isAdmin=${t}
        ></adlar-hub-settings>`;case`room`:return k`<adlar-room-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-room-editor>`;default:return k`<adlar-hub-overview
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-hub-overview>`}}render(){let e=this._view();return k`
      ${this._renderHeader(e)}
      <main
        tabindex="-1"
        @hub-error=${e=>this._error=e.detail.message}
        @hub-navigate=${e=>this._go(e.detail.path)}
        @config-changed=${e=>this._config=e.detail.config}
        @room-saved=${e=>this._onRoomSaved(e.detail.room)}
        @room-deleted=${e=>this._onRoomDeleted(e.detail.roomId)}
      >
        <div class="alert-slot" role="alert">${this._error?k`<div class="banner error">
              <p>${this._error}</p>
              <button
                class="icon-btn dismiss"
                type="button"
                aria-label="Dismiss error"
                @click=${()=>this._error=``}
              >
                ${Q(je)}
              </button>
            </div>`:j}</div>
        ${this._renderBody(e)}
      </main>
    `}static{this.styles=[W,o`
      :host {
        display: block;
        min-block-size: 100dvh;
        background: var(--_bg);
      }
      .toolbar {
        position: sticky;
        inset-block-start: 0;
        z-index: 2;
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 4px 12px;
        min-block-size: var(--header-height, 56px);
        padding-inline: max(8px, env(safe-area-inset-left)) 16px;
        background: var(--app-header-background-color, var(--primary-color, #03a9f4));
        color: var(--app-header-text-color, var(--text-primary-color, #fff));
        border-block-end: var(--app-header-border-bottom, none);
      }
      .toolbar :focus-visible {
        outline-color: currentColor;
      }
      .title {
        font-size: 1.25rem;
        font-weight: 400;
        margin-inline-start: 8px;
      }
      .entry {
        inline-size: auto;
        max-inline-size: 14rem;
        min-block-size: 36px;
        padding-block: 0.2em;
        color: inherit;
        background: color-mix(in srgb, currentColor 12%, transparent);
        border-color: color-mix(in srgb, currentColor 40%, transparent);
      }
      .entry option {
        color: var(--_fg);
        background: var(--_card);
      }
      nav {
        display: flex;
        gap: 4px;
        margin-inline-start: auto;
      }
      nav a {
        display: inline-flex;
        align-items: center;
        min-block-size: 44px;
        padding-inline: 12px;
        color: inherit;
        text-decoration: none;
        border-block-end: 2px solid transparent;
        opacity: 0.85;
      }
      nav a[aria-current="page"] {
        border-block-end-color: currentColor;
        opacity: 1;
        font-weight: 500;
      }
      nav a:hover {
        opacity: 1;
      }
      main {
        display: flex;
        flex-direction: column;
        gap: 16px;
        padding: 16px;
        padding-inline: max(16px, env(safe-area-inset-left)) max(16px, env(safe-area-inset-right));
        max-inline-size: 1400px;
        margin-inline: auto;
      }
      main:focus {
        outline: none;
      }
      .alert-slot:empty {
        display: none;
      }
      .banner p {
        margin: 0;
        flex: 1;
      }
      .banner.error > div {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }
      .dismiss {
        margin: -10px -6px -10px 0;
      }
      .center {
        text-align: center;
        padding-block: 32px;
      }
      .card h2 {
        font-size: 1.25rem;
        margin-block-end: 8px;
      }
      .card p {
        margin: 0;
      }
    `]}};customElements.get(`adlar-heating-panel`)||customElements.define(`adlar-heating-panel`,zt);