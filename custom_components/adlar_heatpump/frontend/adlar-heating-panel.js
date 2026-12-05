var e=globalThis,t=e.ShadowRoot&&(e.ShadyCSS===void 0||e.ShadyCSS.nativeShadow)&&`adoptedStyleSheets`in Document.prototype&&`replace`in CSSStyleSheet.prototype,n=Symbol(),r=new WeakMap,i=class{constructor(e,t,r){if(this._$cssResult$=!0,r!==n)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,n=this.t;if(t&&e===void 0){let t=n!==void 0&&n.length===1;t&&(e=r.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),t&&r.set(n,e))}return e}toString(){return this.cssText}},a=e=>new i(typeof e==`string`?e:e+``,void 0,n),o=(e,...t)=>new i(e.length===1?e[0]:t.reduce((t,n,r)=>t+(e=>{if(!0===e._$cssResult$)return e.cssText;if(typeof e==`number`)return e;throw Error(`Value passed to 'css' function must be a 'css' function result: `+e+`. Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.`)})(n)+e[r+1],e[0]),e,n),s=(n,r)=>{if(t)n.adoptedStyleSheets=r.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let t of r){let r=document.createElement(`style`),i=e.litNonce;i!==void 0&&r.setAttribute(`nonce`,i),r.textContent=t.cssText,n.appendChild(r)}},c=t?e=>e:e=>e instanceof CSSStyleSheet?(e=>{let t=``;for(let n of e.cssRules)t+=n.cssText;return a(t)})(e):e,{is:l,defineProperty:u,getOwnPropertyDescriptor:d,getOwnPropertyNames:f,getOwnPropertySymbols:ee,getPrototypeOf:te}=Object,p=globalThis,m=p.trustedTypes,ne=m?m.emptyScript:``,re=p.reactiveElementPolyfillSupport,h=(e,t)=>e,ie={toAttribute(e,t){switch(t){case Boolean:e=e?ne:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},ae=(e,t)=>!l(e,t),oe={attribute:!0,type:String,converter:ie,reflect:!1,useDefault:!1,hasChanged:ae};Symbol.metadata??=Symbol(`metadata`),p.litPropertyMetadata??=new WeakMap;var g=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=oe){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(e,n,t);r!==void 0&&u(this.prototype,e,r)}}static getPropertyDescriptor(e,t,n){let{get:r,set:i}=d(this.prototype,e)??{get(){return this[t]},set(e){this[t]=e}};return{get:r,set(t){let a=r?.call(this);i?.call(this,t),this.requestUpdate(e,a,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??oe}static _$Ei(){if(this.hasOwnProperty(h(`elementProperties`)))return;let e=te(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(h(`finalized`)))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(h(`properties`))){let e=this.properties,t=[...f(e),...ee(e)];for(let n of t)this.createProperty(n,e[n])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[e,n]of t)this.elementProperties.set(e,n)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let n=this._$Eu(e,t);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let e of n)t.unshift(c(e))}else e!==void 0&&t.push(c(e));return t}static _$Eu(e,t){let n=t.attribute;return!1===n?void 0:typeof n==`string`?n:typeof e==`string`?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return s(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),r=this.constructor._$Eu(e,n);if(r!==void 0&&!0===n.reflect){let i=(n.converter?.toAttribute===void 0?ie:n.converter).toAttribute(t,n.type);this._$Em=e,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(e,t){let n=this.constructor,r=n._$Eh.get(e);if(r!==void 0&&this._$Em!==r){let e=n.getPropertyOptions(r),i=typeof e.converter==`function`?{fromAttribute:e.converter}:e.converter?.fromAttribute===void 0?ie:e.converter;this._$Em=r;let a=i.fromAttribute(t,e.type);this[r]=a??this._$Ej?.get(r)??a,this._$Em=null}}requestUpdate(e,t,n,r=!1,i){if(e!==void 0){let a=this.constructor;if(!1===r&&(i=this[e]),n??=a.getPropertyOptions(e),!((n.hasChanged??ae)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,n))))return;this.C(e,t,n)}!1===this.isUpdatePending&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),!0!==i||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),!0===r&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[e,t]of this._$Ep)this[e]=t;this._$Ep=void 0}let e=this.constructor.elementProperties;if(e.size>0)for(let[t,n]of e){let{wrapped:e}=n,r=this[t];!0!==e||this._$AL.has(t)||r===void 0||this.C(t,void 0,n,r)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(e=>e.hostUpdate?.()),this.update(t)):this._$EM()}catch(t){throw e=!1,this._$EM(),t}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(e){}firstUpdated(e){}};g.elementStyles=[],g.shadowRootOptions={mode:`open`},g[h(`elementProperties`)]=new Map,g[h(`finalized`)]=new Map,re?.({ReactiveElement:g}),(p.reactiveElementVersions??=[]).push(`2.1.2`);var se=globalThis,ce=e=>e,le=se.trustedTypes,ue=le?le.createPolicy(`lit-html`,{createHTML:e=>e}):void 0,de=`$lit$`,_=`lit$${Math.random().toFixed(9).slice(2)}$`,fe=`?`+_,pe=`<${fe}>`,v=document,y=()=>v.createComment(``),me=e=>e===null||typeof e!=`object`&&typeof e!=`function`,he=Array.isArray,ge=e=>he(e)||typeof e?.[Symbol.iterator]==`function`,_e=`[ 	
\f\r]`,ve=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,ye=/-->/g,be=/>/g,b=RegExp(`>|${_e}(?:([^\\s"'>=/]+)(${_e}*=${_e}*(?:[^ \t\n\f\r"'\`<>=]|("|')|))|$)`,`g`),xe=/'/g,Se=/"/g,Ce=/^(?:script|style|textarea|title)$/i,we=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),x=we(1),S=we(2),C=Symbol.for(`lit-noChange`),w=Symbol.for(`lit-nothing`),Te=new WeakMap,T=v.createTreeWalker(v,129);function Ee(e,t){if(!he(e)||!e.hasOwnProperty(`raw`))throw Error(`invalid template strings array`);return ue===void 0?t:ue.createHTML(t)}var De=(e,t)=>{let n=e.length-1,r=[],i,a=t===2?`<svg>`:t===3?`<math>`:``,o=ve;for(let t=0;t<n;t++){let n=e[t],s,c,l=-1,u=0;for(;u<n.length&&(o.lastIndex=u,c=o.exec(n),c!==null);)u=o.lastIndex,o===ve?c[1]===`!--`?o=ye:c[1]===void 0?c[2]===void 0?c[3]!==void 0&&(o=b):(Ce.test(c[2])&&(i=RegExp(`</`+c[2],`g`)),o=b):o=be:o===b?c[0]===`>`?(o=i??ve,l=-1):c[1]===void 0?l=-2:(l=o.lastIndex-c[2].length,s=c[1],o=c[3]===void 0?b:c[3]===`"`?Se:xe):o===Se||o===xe?o=b:o===ye||o===be?o=ve:(o=b,i=void 0);let d=o===b&&e[t+1].startsWith(`/>`)?` `:``;a+=o===ve?n+pe:l>=0?(r.push(s),n.slice(0,l)+de+n.slice(l)+_+d):n+_+(l===-2?t:d)}return[Ee(e,a+(e[n]||`<?>`)+(t===2?`</svg>`:t===3?`</math>`:``)),r]},Oe=class e{constructor({strings:t,_$litType$:n},r){let i;this.parts=[];let a=0,o=0,s=t.length-1,c=this.parts,[l,u]=De(t,n);if(this.el=e.createElement(l,r),T.currentNode=this.el.content,n===2||n===3){let e=this.el.content.firstChild;e.replaceWith(...e.childNodes)}for(;(i=T.nextNode())!==null&&c.length<s;){if(i.nodeType===1){if(i.hasAttributes())for(let e of i.getAttributeNames())if(e.endsWith(de)){let t=u[o++],n=i.getAttribute(e).split(_),r=/([.?@])?(.*)/.exec(t);c.push({type:1,index:a,name:r[2],strings:n,ctor:r[1]===`.`?je:r[1]===`?`?Me:r[1]===`@`?Ne:D}),i.removeAttribute(e)}else e.startsWith(_)&&(c.push({type:6,index:a}),i.removeAttribute(e));if(Ce.test(i.tagName)){let e=i.textContent.split(_),t=e.length-1;if(t>0){i.textContent=le?le.emptyScript:``;for(let n=0;n<t;n++)i.append(e[n],y()),T.nextNode(),c.push({type:2,index:++a});i.append(e[t],y())}}}else if(i.nodeType===8){if(i.data===fe)c.push({type:2,index:a});else{let e=-1;for(;(e=i.data.indexOf(_,e+1))!==-1;)c.push({type:7,index:a}),e+=_.length-1}}a++}}static createElement(e,t){let n=v.createElement(`template`);return n.innerHTML=e,n}};function E(e,t,n=e,r){if(t===C)return t;let i=r===void 0?n._$Cl:n._$Co?.[r],a=me(t)?void 0:t._$litDirective$;return i?.constructor!==a&&(i?._$AO?.(!1),a===void 0?i=void 0:(i=new a(e),i._$AT(e,n,r)),r===void 0?n._$Cl=i:(n._$Co??=[])[r]=i),i!==void 0&&(t=E(e,i._$AS(e,t.values),i,r)),t}var ke=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,r=(e?.creationScope??v).importNode(t,!0);T.currentNode=r;let i=T.nextNode(),a=0,o=0,s=n[0];for(;s!==void 0;){if(a===s.index){let t;s.type===2?t=new Ae(i,i.nextSibling,this,e):s.type===1?t=new s.ctor(i,s.name,s.strings,this,e):s.type===6&&(t=new Pe(i,this,e)),this._$AV.push(t),s=n[++o]}a!==s?.index&&(i=T.nextNode(),a++)}return T.currentNode=v,r}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings===void 0?n._$AI(e[t]):(n._$AI(e,n,t),t+=n.strings.length-2)),t++}},Ae=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,r){this.type=2,this._$AH=w,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=E(this,e,t),me(e)?e===w||e==null||e===``?(this._$AH!==w&&this._$AR(),this._$AH=w):e!==this._$AH&&e!==C&&this._(e):e._$litType$===void 0?e.nodeType===void 0?ge(e)?this.k(e):this._(e):this.T(e):this.$(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==w&&me(this._$AH)?this._$AA.nextSibling.data=e:this.T(v.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,r=typeof n==`number`?this._$AC(e):(n.el===void 0&&(n.el=Oe.createElement(Ee(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let e=new ke(r,this),n=e.u(this.options);e.p(t),this.T(n),this._$AH=e}}_$AC(e){let t=Te.get(e.strings);return t===void 0&&Te.set(e.strings,t=new Oe(e)),t}k(t){he(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let a of t)i===n.length?n.push(r=new e(this.O(y()),this.O(y()),this,this.options)):r=n[i],r._$AI(a),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let t=ce(e).nextSibling;ce(e).remove(),e=t}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},D=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,r,i){this.type=1,this._$AH=w,this._$AN=void 0,this.element=e,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==``||n[1]!==``?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=w}_$AI(e,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)e=E(this,e,t,0),a=!me(e)||e!==this._$AH&&e!==C,a&&(this._$AH=e);else{let r=e,o,s;for(e=i[0],o=0;o<i.length-1;o++)s=E(this,r[n+o],t,o),s===C&&(s=this._$AH[o]),a||=!me(s)||s!==this._$AH[o],s===w?e=w:e!==w&&(e+=(s??``)+i[o+1]),this._$AH[o]=s}a&&!r&&this.j(e)}j(e){e===w?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??``)}},je=class extends D{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===w?void 0:e}},Me=class extends D{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==w)}},Ne=class extends D{constructor(e,t,n,r,i){super(e,t,n,r,i),this.type=5}_$AI(e,t=this){if((e=E(this,e,t,0)??w)===C)return;let n=this._$AH,r=e===w&&n!==w||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,i=e!==w&&(n===w||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH==`function`?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},Pe=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){E(this,e)}},Fe={M:de,P:_,A:fe,C:1,L:De,R:ke,D:ge,V:E,I:Ae,H:D,N:Me,U:Ne,B:je,F:Pe},Ie=se.litHtmlPolyfillSupport;Ie?.(Oe,Ae),(se.litHtmlVersions??=[]).push(`3.3.3`);var Le=(e,t,n)=>{let r=n?.renderBefore??t,i=r._$litPart$;if(i===void 0){let e=n?.renderBefore??null;r._$litPart$=i=new Ae(t.insertBefore(y(),e),e,void 0,n??{})}return i._$AI(e),i},Re=globalThis,O=class extends g{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Le(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return C}};O._$litElement$=!0,O.finalized=!0,Re.litElementHydrateSupport?.({LitElement:O});var ze=Re.litElementPolyfillSupport;ze?.({LitElement:O}),(Re.litElementVersions??=[]).push(`4.2.2`);var Be=`M16 17V19H2V17S2 13 9 13 16 17 16 17M12.5 7.5A3.5 3.5 0 1 0 9 11A3.5 3.5 0 0 0 12.5 7.5M15.94 13A5.32 5.32 0 0 1 18 17V19H22V17S22 13.37 15.94 13M15 4A3.39 3.39 0 0 0 13.07 4.59A5 5 0 0 1 13.07 10.41A3.39 3.39 0 0 0 15 11A3.5 3.5 0 0 0 15 4Z`,Ve=`M12,4A4,4 0 0,1 16,8C16,9.95 14.6,11.58 12.75,11.93L8.07,7.25C8.42,5.4 10.05,4 12,4M12.28,14L18.28,20L20,21.72L18.73,23L15.73,20H4V18C4,16.16 6.5,14.61 9.87,14.14L2.78,7.05L4.05,5.78L12.28,14M20,18V19.18L15.14,14.32C18,14.93 20,16.35 20,18Z`,He=`M13,13H11V7H13M13,17H11V15H13M12,2A10,10 0 0,0 2,12A10,10 0 0,0 12,22A10,10 0 0,0 22,12A10,10 0 0,0 12,2Z`,Ue=`M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z`,We=`M19,3H18V1H16V3H8V1H6V3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H10V19H5V8H19V9H21V5A2,2 0 0,0 19,3M21.7,13.35L20.7,14.35L18.65,12.35L19.65,11.35C19.85,11.14 20.19,11.13 20.42,11.35L21.7,12.63C21.89,12.83 21.89,13.15 21.7,13.35M12,18.94L18.07,12.88L20.12,14.88L14.06,21H12V18.94Z`,Ge=`M16,11.78L20.24,4.45L21.97,5.45L16.74,14.5L10.23,10.75L5.46,19H22V21H2V3H4V17.54L9.5,8L16,11.78Z`,Ke=`M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z`,qe=`M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z`,Je=`M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z`,Ye=`M17.66 11.2C17.43 10.9 17.15 10.64 16.89 10.38C16.22 9.78 15.46 9.35 14.82 8.72C13.33 7.26 13 4.85 13.95 3C13 3.23 12.17 3.75 11.46 4.32C8.87 6.4 7.85 10.07 9.07 13.22C9.11 13.32 9.15 13.42 9.15 13.55C9.15 13.77 9 13.97 8.8 14.05C8.57 14.15 8.33 14.09 8.14 13.93C8.08 13.88 8.04 13.83 8 13.76C6.87 12.33 6.69 10.28 7.45 8.64C5.78 10 4.87 12.3 5 14.47C5.06 14.97 5.12 15.47 5.29 15.97C5.43 16.57 5.7 17.17 6 17.7C7.08 19.43 8.95 20.67 10.96 20.92C13.1 21.19 15.39 20.8 17.03 19.32C18.86 17.66 19.5 15 18.56 12.72L18.43 12.46C18.22 12 17.66 11.2 17.66 11.2M14.5 17.5C14.22 17.74 13.76 18 13.4 18.1C12.28 18.5 11.16 17.94 10.5 17.28C11.69 17 12.4 16.12 12.61 15.23C12.78 14.43 12.46 13.77 12.33 13C12.21 12.26 12.23 11.63 12.5 10.94C12.69 11.32 12.89 11.7 13.13 12C13.9 13 15.11 13.44 15.37 14.8C15.41 14.94 15.43 15.08 15.43 15.23C15.46 16.05 15.1 16.95 14.5 17.5H14.5Z`,Xe=`M7,2V13H10V22L17,10H13L17,2H7Z`,Ze=`M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z`,Qe=`M19,13H5V11H19V13Z`,$e=`M14,3V5H17.59L7.76,14.83L9.17,16.24L19,6.41V10H21V3M19,19H5V5H12V3H5C3.89,3 3,3.9 3,5V19A2,2 0 0,0 5,21H19A2,2 0 0,0 21,19V12H19V19Z`,et=`M20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18,2.9 17.35,2.9 16.96,3.29L15.12,5.12L18.87,8.87M3,17.25V21H6.75L17.81,9.93L14.06,6.18L3,17.25Z`,tt=`M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z`,nt=`M13.13 22.19L11.5 18.36C13.07 17.78 14.54 17 15.9 16.09L13.13 22.19M5.64 12.5L1.81 10.87L7.91 8.1C7 9.46 6.22 10.93 5.64 12.5M21.61 2.39C21.61 2.39 16.66 .269 11 5.93C8.81 8.12 7.5 10.53 6.65 12.64C6.37 13.39 6.56 14.21 7.11 14.77L9.24 16.89C9.79 17.45 10.61 17.63 11.36 17.35C13.5 16.53 15.88 15.19 18.07 13C23.73 7.34 21.61 2.39 21.61 2.39M14.54 9.46C13.76 8.68 13.76 7.41 14.54 6.63S16.59 5.85 17.37 6.63C18.14 7.41 18.15 8.68 17.37 9.46C16.59 10.24 15.32 10.24 14.54 9.46M8.88 16.53L7.47 15.12L8.88 16.53M6.24 22L9.88 18.36C9.54 18.27 9.21 18.12 8.91 17.91L4.83 22H6.24M2 22H3.41L8.18 17.24L6.76 15.83L2 20.59V22M2 19.17L6.09 15.09C5.88 14.79 5.73 14.47 5.64 14.12L2 17.76V19.17Z`,rt=`M8 17.85C8 19.04 7.11 20 6 20S4 19.04 4 17.85C4 16.42 6 14 6 14S8 16.42 8 17.85M16.46 12V10.56L18.46 9.43L20.79 10.05L21.31 8.12L19.54 7.65L20 5.88L18.07 5.36L17.45 7.69L15.45 8.82L13 7.38V5.12L14.71 3.41L13.29 2L12 3.29L10.71 2L9.29 3.41L11 5.12V7.38L8.5 8.82L6.5 7.69L5.92 5.36L4 5.88L4.47 7.65L2.7 8.12L3.22 10.05L5.55 9.43L7.55 10.56V12H2V13H22V12H16.46M9.5 12V10.56L12 9.11L14.5 10.56V12H9.5M20 17.85C20 19.04 19.11 20 18 20S16 19.04 16 17.85C16 16.42 18 14 18 14S20 16.42 20 17.85M14 20.85C14 22.04 13.11 23 12 23S10 22.04 10 20.85C10 19.42 12 17 12 17S14 19.42 14 20.85Z`,it=`M16,18L18.29,15.71L13.41,10.83L9.41,14.83L2,7.41L3.41,6L9.41,12L13.41,8L19.71,14.29L22,12V18H16Z`,at=`M22,12L18,8V11H3V13H18V16L22,12Z`,ot=`M16,6L18.29,8.29L13.41,13.17L9.41,9.17L2,16.59L3.41,18L9.41,12L13.41,16L19.71,9.71L22,12V6H16Z`,st=`M8 2C6.89 2 6 2.89 6 4V16C6 17.11 6.89 18 8 18H9V20H6V22H9C10.11 22 11 21.11 11 20V18H13V20C13 21.11 13.89 22 15 22H18V20H15V18H16C17.11 18 18 17.11 18 16V4C18 2.89 17.11 2 16 2H8M12 4.97A2 2 0 0 1 14 6.97A2 2 0 0 1 12 8.97A2 2 0 0 1 10 6.97A2 2 0 0 1 12 4.97M10 14.5H14V16H10V14.5Z`,ct=`M21 20V2H3V20H1V23H23V20M19 4V11H17V4M5 4H7V11H5M5 20V13H7V20M9 20V4H15V20M17 20V13H19V20Z`,k=[`mon`,`tue`,`wed`,`thu`,`fri`,`sat`,`sun`],A=`adlar_heatpump/hub`,lt=()=>Object.fromEntries(k.map(e=>[e,[]])),ut=e=>({...e,schedule:{...lt(),...e.schedule??{}},use_presence:e.use_presence??!0,follow_area:e.follow_area??!1,auto_created:e.auto_created??!1}),dt={away_temp:16,away_delay_min:15,presence_entities:[],holiday_temp:12,override_default:`next_change`,preheat_enabled:!0,max_preheat_min:180,price_aware:!1,price_preheat_c:.5,price_setback_c:1,auto_rooms:!0},j=e=>({...e,rooms:e.rooms.map(ut),settings:{...dt,...e.settings},holiday:e.holiday??{enabled:!1,until:null},excluded_areas:e.excluded_areas??[]}),ft=async e=>(await e.callWS({type:`${A}/entries`})).entries,pt=async(e,t)=>j((await e.callWS({type:`${A}/config/get`,entry_id:t})).config),mt=async(e,t,n)=>j((await e.callWS({type:`${A}/settings/save`,entry_id:t,settings:n})).config),ht=async(e,t,n)=>j((await e.callWS({type:`${A}/enabled/set`,entry_id:t,enabled:n})).config),gt=async(e,t,n,r)=>j((await e.callWS({type:`${A}/holiday/set`,entry_id:t,enabled:n,until:r})).config),_t=async(e,t,n)=>ut((await e.callWS({type:`${A}/room/save`,entry_id:t,room:n})).room),vt=async(e,t,n,r)=>ut((await e.callWS({type:`${A}/room/override`,entry_id:t,room_id:n,...r})).room),yt=async(e,t,n)=>ut((await e.callWS({type:`${A}/room/override`,entry_id:t,room_id:n,clear:!0})).room),bt=async(e,t,n)=>{await e.callWS({type:`${A}/room/delete`,entry_id:t,room_id:n})},xt=async(e,t,n,r)=>{await e.callWS({type:`${A}/room/boost`,entry_id:t,room_id:n,...r===void 0?{}:{minutes:r}})},St=async(e,t,n,r)=>{await e.callWS({type:`${A}/room/mode`,entry_id:t,room_id:n,mode:r})},Ct=async(e,t,n)=>e.callWS({type:`${A}/area/suggest`,entry_id:t,area_id:n}),wt=async(e,t)=>{let n=await e.callWS({type:`${A}/areas/sync`,entry_id:t});return{...n,config:j(n.config)}},Tt=async(e,t,n,r)=>j((await e.callWS({type:`${A}/areas/exclude`,entry_id:t,area_id:n,excluded:r})).config),Et=async(e,t,n)=>{let r=await e.callWS({type:`${A}/room/insights`,entry_id:t,room_id:n});return{learning:r.learning??null,accuracy:r.accuracy??[]}},Dt=async(e,t,n)=>{await e.callWS({type:`${A}/learning/reset`,entry_id:t,...n===void 0?{}:{room_id:n}})},Ot=(e,t,n)=>e.connection.subscribeMessage(n,{type:`${A}/subscribe`,entry_id:t}),M=e=>{if(e&&typeof e==`object`){let t=e;if(t.message)return t.code?`${t.message} (${t.code})`:t.message}return String(e)},kt=e=>e??w,N={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},At=e=>(...t)=>({_$litDirective$:e,values:t}),jt=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}},{I:Mt}=Fe,Nt=e=>e.strings===void 0,Pt={},Ft=(e,t=Pt)=>e._$AH=t,It=At(class extends jt{constructor(e){if(super(e),e.type!==N.PROPERTY&&e.type!==N.ATTRIBUTE&&e.type!==N.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Nt(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[t]){if(t===C||t===w)return t;let n=e.element,r=e.name;if(e.type===N.PROPERTY){if(t===n[r])return C}else if(e.type===N.BOOLEAN_ATTRIBUTE){if(!!t===n.hasAttribute(r))return C}else if(e.type===N.ATTRIBUTE&&n.getAttribute(r)===t+``)return C;return Ft(e),t}}),P=o`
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

  /** Small label, e.g. "From area" on rooms that follow their Home Assistant area. */
  .badge {
    display: inline-block;
    font-size: 0.75rem;
    font-weight: 500;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid var(--_divider);
    color: var(--_fg2);
    white-space: nowrap;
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
  input:user-invalid,
  input[aria-invalid="true"] {
    border-color: var(--_error);
  }
  .error-text {
    color: var(--_error);
    font-size: 0.875rem;
    margin: 0;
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

  /* Native modal dialog */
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
    display: flex;
    justify-content: flex-end;
    gap: 12px;
    flex-wrap: wrap;
    margin-block-start: 16px;
  }

  /* Decorative 24 h timeline with comfort periods */
  .day-bar {
    position: relative;
    block-size: 14px;
    border-radius: 4px;
    background-color: color-mix(in srgb, var(--_ok) 14%, transparent);
    background-image: repeating-linear-gradient(
      to right,
      var(--_divider) 0 1px,
      transparent 1px 25%
    );
    overflow: hidden;
  }
  .day-bar .period {
    position: absolute;
    inset-block: 0;
    background: var(--_heat);
  }
  .hour-scale {
    position: relative;
    block-size: 1.2em;
    font-size: 0.75rem;
    color: var(--_fg2);
    font-variant-numeric: tabular-nums;
  }
  .hour-scale span {
    position: absolute;
    translate: -50% 0;
  }
  .hour-scale span:first-child {
    translate: 0 0;
  }
  .hour-scale span:last-child {
    translate: -100% 0;
  }
  .legend {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    font-size: 0.875rem;
    color: var(--_fg2);
  }
  .legend span::before {
    content: "";
    display: inline-block;
    inline-size: 0.8em;
    block-size: 0.8em;
    margin-inline-end: 0.3em;
    border-radius: 2px;
    background: var(--_heat);
    vertical-align: -0.05em;
  }
  .legend span.eco::before {
    background: color-mix(in srgb, var(--_ok) 30%, transparent);
  }

  @media (prefers-reduced-motion: reduce) {
    *,
    *::before {
      transition: none !important;
    }
  }
`,F=(e,t,n={},r={})=>{e.dispatchEvent(new CustomEvent(t,{detail:n,bubbles:r.bubbles??!0,composed:r.composed??!0}))},Lt=(e,t=!1)=>{t?history.replaceState(history.state,``,e):history.pushState(null,``,e),F(window,`location-changed`,{replace:t})},I=e=>customElements.get(e)!==void 0,L=e=>{if(e==null||e===``)return null;if(typeof e==`number`)return new Date(e<0xe8d4a51000?e*1e3:e);let t=new Date(e);return Number.isNaN(t.getTime())?null:t},R=e=>e.locale?.language??e.language??navigator.language,z=(e,t,n=1,r=``)=>{if(t==null||!Number.isFinite(t))return`—`;let i=new Intl.NumberFormat(R(e),{minimumFractionDigits:n,maximumFractionDigits:n}).format(t);return r?`${i}${r===`%`?``:`\xA0`}${r}`:i},B=e=>e.config.unit_system?.temperature??`°C`,V=(e,t)=>z(e,t,1,B(e)),Rt=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=z(e,Math.abs(t),1,B(e));return t>0?`+${n}`:t<0?`−${n}`:n},zt=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=e.config.currency;try{if(n)return new Intl.NumberFormat(R(e),{style:`currency`,currency:n}).format(t)}catch{}return z(e,t,2)},Bt=(e,t)=>t?new Intl.DateTimeFormat(R(e),{timeStyle:`short`}).format(t):`—`,Vt=(e,t)=>e.getFullYear()===t.getFullYear()&&e.getMonth()===t.getMonth()&&e.getDate()===t.getDate(),H=(e,t,n=new Date)=>{if(!t)return`—`;if(Vt(t,n))return Bt(e,t);let r=Math.abs(t.getTime()-n.getTime())<5184e5?{weekday:`short`,hour:`2-digit`,minute:`2-digit`}:{dateStyle:`medium`,timeStyle:`short`};return new Intl.DateTimeFormat(R(e),r).format(t)},Ht=e=>String(e).padStart(2,`0`),Ut=e=>e?`${e.getFullYear()}-${Ht(e.getMonth()+1)}-${Ht(e.getDate())}T${Ht(e.getHours())}:${Ht(e.getMinutes())}`:``,Wt=e=>{if(!e)return null;let t=new Date(e);return Number.isNaN(t.getTime())?null:t.toISOString()},Gt=(e,t)=>e.states[t]?.attributes.friendly_name??t,U=(e,t)=>t&&e.areas?.[t]?.name||t||``,Kt=(e,t)=>{let n=e.entities?.[t];return n?n.area_id?n.area_id:n.device_id&&e.devices?.[n.device_id]?.area_id||null:null},qt={trv_unavailable:`A radiator valve is unavailable`,sensor_stale:`A temperature sensor has not reported recently`,sensor_unavailable:`A temperature sensor is unavailable`,conflict:`A radiator valve is also controlled by another integration (RoomMind / Better Thermostat)`,no_valve:`No valve position is known for a radiator valve; demand uses the room deficit only`,no_valve_any:`Your TRVs don't report valve position, so demand is based on room temperatures`,heat_pump_unavailable:`The heat pump is unavailable`,dhw_only:`The heat pump is in a hot-water-only mode; space heating is not possible`,no_rooms:`No rooms configured yet`,too_many_rooms:`There are more areas with radiator valves than the hub can hold (50 rooms); some areas have no room`,no_temperature:`No temperature is known for this room (sensor and radiator valves unavailable)`,adaptive_control_off:`Adaptive control is off or does not apply its setpoint; the flow adjustment is shown but not applied`,heat_pump_cooling:`The heat pump is cooling; the hub does not switch it`,no_price_data:`Price-aware heating is on, but no electricity price data is available; it is inactive until prices arrive`,heat_pump_off:`A room calls for heat but the heat pump was switched off outside the hub; switch it on to heat`,heating_curve_active:`The heat pump's own heating curve is active and overrides the adaptive control setpoint. Set Heating curve to Off; for weather compensation use Positional mode with "Copy once into the app curve"`,trv_not_responding:`A radiator valve does not respond to setpoint changes; the hub retries less and less often`},Jt=(e,t,n)=>{let r=qt[t.key]??t.key.replaceAll(`_`,` `),i=[];return n&&i.push(n),t.entity_id&&i.push(Gt(e,t.entity_id)),t.curve&&i.push(`curve ${t.curve}`),i.length?`${r}: ${i.join(` · `)}`:r},Yt={valve_open:`A valve is fully open and its room is still below target`,valves_throttled:`All calling valves are throttling`,no_demand:`No room is calling for heat`,hold:`Holding`,min_run:`Waiting for minimum run time`,min_off:`Waiting for minimum off time`,deficit:`Following the weighted room deficit`,disabled:`Hub disabled`,off:`Flow control off`},Xt=e=>e?Yt[e]??e.replaceAll(`_`,` `):`—`,W=(e,t)=>x`<svg
    class="icon"
    viewBox="0 0 24 24"
    aria-hidden=${t?`false`:`true`}
    role=${kt(t?`img`:void 0)}
    aria-label=${kt(t)}
    focusable="false"
  >
    ${S`<path d=${e}></path>`}
  </svg>`,Zt=0,Qt=e=>`${e}-${++Zt}`,$t=[`ha-selector`,`ha-switch`],en=!1,tn=async()=>{if(!(en||I(`ha-selector`))){en=!0;try{await Promise.race([customElements.whenDefined(`partial-panel-resolver`),new Promise((e,t)=>setTimeout(()=>t(Error(`timeout`)),5e3))]);let e=document.createElement(`partial-panel-resolver`);e.hass={panels:[{url_path:`tmp`,component_name:`config`}]},e._updateRoutes?.(),await e.routerOptions?.routes?.tmp?.load?.(),await customElements.whenDefined(`ha-panel-config`),await document.createElement(`ha-panel-config`).routerOptions?.routes?.automation?.load?.()}catch{}}},nn=e=>{for(let t of $t)I(t)||customElements.whenDefined(t).then(()=>e.requestUpdate())},G=e=>I(`ha-switch`)?x`<ha-switch
        id=${e.id}
        .checked=${It(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      ></ha-switch>`:x`<input
        id=${e.id}
        class="switch"
        type="checkbox"
        role="switch"
        .checked=${It(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      />`,rn=class extends O{static{this.properties={hass:{attribute:!1},kind:{},label:{},helper:{},value:{attribute:!1},multiple:{type:Boolean},disabled:{type:Boolean},filters:{attribute:!1},exclude:{attribute:!1},areaId:{attribute:!1},_query:{state:!0}}}constructor(){super(),this._id=Qt(`picker`),this.kind=`entity`,this.label=``,this.helper=``,this.value=null,this.multiple=!1,this.disabled=!1,this.filters=[],this.exclude=[],this.areaId=null,this._query=``}connectedCallback(){super.connectedCallback(),I(`ha-selector`)||customElements.whenDefined(`ha-selector`).then(()=>this.requestUpdate())}_emit(e){this.value=e,F(this,`value-changed`,{value:e},{composed:!1})}render(){return I(`ha-selector`)?this._renderHa():this._renderNative()}_selector(){if(this.kind===`area`)return{area:{}};let e=this.filters.flatMap(e=>e.device_class?.length?e.device_class.map(t=>({domain:e.domain,device_class:t})):[{domain:e.domain}]);return{entity:{multiple:this.multiple,filter:e,...this.exclude.length?{exclude_entities:this.exclude}:{}}}}_renderHa(){let e=this.multiple?Array.isArray(this.value)?this.value:[]:this.value;return x`<ha-selector
      .hass=${this.hass}
      .selector=${this._selector()}
      .value=${e??void 0}
      .label=${this.label}
      .helper=${this.helper||void 0}
      .disabled=${this.disabled}
      .required=${!1}
      @value-changed=${e=>{e.stopPropagation();let t=e.detail.value;this.multiple?this._emit(Array.isArray(t)?t:[]):this._emit(typeof t==`string`&&t?t:null)}}
    ></ha-selector>`}_matches(e){let[t]=e.entity_id.split(`.`);return this.exclude.includes(e.entity_id)||this.hass.entities?.[e.entity_id]?.hidden?!1:this.filters.some(n=>n.domain===t&&(!n.device_class?.length||n.device_class.includes(e.attributes.device_class??``))&&(!n.unit||e.attributes.unit_of_measurement===n.unit))}_options(){if(this.kind===`area`)return Object.values(this.hass.areas??{}).map(e=>({value:e.area_id,label:e.name,inArea:!1})).sort((e,t)=>e.label.localeCompare(t.label));let e=new Set(Array.isArray(this.value)?this.value:this.value?[this.value]:[]),t=Object.values(this.hass.states).filter(t=>this._matches(t)||e.has(t.entity_id)).map(e=>({value:e.entity_id,label:Gt(this.hass,e.entity_id),inArea:!!this.areaId&&Kt(this.hass,e.entity_id)===this.areaId}));for(let n of e)this.hass.states[n]||t.push({value:n,label:n,inArea:!1});return t.sort((e,t)=>Number(t.inArea)-Number(e.inArea)||e.label.localeCompare(t.label))}_renderNative(){let e=`${this._id}-help`,t=this._options(),n=this.helper?x`<span id=${e} class="hint">${this.helper}</span>`:w;if(!this.multiple){let r=typeof this.value==`string`?this.value:``;return x`<div class="field">
        <label for=${this._id}>${this.label}</label>
        <select
          id=${this._id}
          ?disabled=${this.disabled}
          aria-describedby=${kt(this.helper?e:void 0)}
          @change=${e=>{let t=e.target.value;this._emit(t||null)}}
        >
          <option value="" ?selected=${r===``}>— None —</option>
          ${t.map(e=>x`<option value=${e.value} ?selected=${e.value===r}>
                ${e.label}${e.inArea?` (${U(this.hass,this.areaId)})`:``}
              </option>`)}
        </select>
        ${n}
      </div>`}let r=new Set(Array.isArray(this.value)?this.value:[]),i=this._query.trim().toLowerCase(),a=t.filter(e=>r.has(e.value)||!i||e.label.toLowerCase().includes(i)||e.value.toLowerCase().includes(i));return a.sort((e,t)=>Number(r.has(t.value))-Number(r.has(e.value))),x`<fieldset
      class="multi"
      ?disabled=${this.disabled}
      aria-describedby=${kt(this.helper?e:void 0)}
    >
      <legend>${this.label}</legend>
      ${n}
      ${t.length>8?x`<label class="visually-hidden" for=${`${this._id}-q`}>Filter ${this.label}</label>
            <input
              id=${`${this._id}-q`}
              type="search"
              placeholder="Filter…"
              autocomplete="off"
              spellcheck="false"
              .value=${this._query}
              @input=${e=>this._query=e.target.value}
            />`:w}
      ${a.length===0?x`<p class="hint">No matching entities.</p>`:x`<ul class="options">
            ${a.map((e,n)=>{let i=`${this._id}-${n}`;return x`<li>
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
    </fieldset>`}static{this.styles=[P,o`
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
    `]}};customElements.get(`adlar-picker`)||customElements.define(`adlar-picker`,rn);var an=36e5,on=864e5,K=async(e,t,n,r,i)=>t.length?await e.callWS({type:`history/history_during_period`,start_time:n.toISOString(),end_time:r.toISOString(),entity_ids:t,include_start_time_state:!0,significant_changes_only:!0,minimal_response:!i,no_attributes:!i})??{}:{},sn=async(e,t,n,r,i,a)=>t.length?await e.callWS({type:`recorder/statistics_during_period`,start_time:n.toISOString(),end_time:r.toISOString(),statistic_ids:t,period:i,types:a})??{}:{},cn=(e,t)=>Math.max(t,e.lu*1e3),ln=e=>{if(typeof e==`number`)return Number.isFinite(e)?e:null;if(typeof e==`string`&&e.trim()!==``){let t=Number(e);return Number.isFinite(t)?t:null}return null},un=(e,t)=>(e??[]).map(e=>({t:cn(e,t),v:ln(e.s)})),dn=(e,t,n)=>{let r=[],i=null;for(let a of e??[]){let e=a.s===`unavailable`||a.s===`unknown`;a.a&&(i=ln(a.a[t]));let o=e?null:i;r.length&&r[r.length-1].v===o||r.push({t:cn(a,n),v:o})}return r},fn=(e,t,n,r)=>{let i=[],a=null;for(let r of e??[]){let e=cn(r,n),o=t(r);o&&a===null?a=e:!o&&a!==null&&(e>a&&i.push([a,e]),a=null)}return a!==null&&r>a&&i.push([a,r]),i},pn=(e,t=new Date)=>new Date(t.getFullYear(),t.getMonth(),t.getDate()-e),mn=e=>`${e.getFullYear()}-${e.getMonth()}-${e.getDate()}`,hn=(e,t=new Date)=>Array.from({length:e},(n,r)=>({t:pn(e-1-r,t).getTime(),v:null})),gn=(e,t)=>{let n=new Map;for(let e of t??[]){let t=e.change??e.max??null;t!==null&&Number.isFinite(t)&&n.set(mn(new Date(e.start)),t)}return e.map(e=>({t:e.t,v:n.get(mn(new Date(e.t)))??null}))},_n=(e,t)=>{let n=new Map,r=e[0]?.t??0;for(let e of t??[]){if(e.lu*1e3<=r)continue;let t=ln(e.s);if(t===null)continue;let i=mn(new Date(e.lu*1e3));n.set(i,Math.max(t,n.get(i)??-1/0))}return e.map(e=>({t:e.t,v:n.get(mn(new Date(e.t)))??null}))},q={top:24,right:12,bottom:26,left:44},J=180,vn=60,yn=(e,t,n)=>Math.min(n,Math.max(t,e)),Y=e=>(Math.round(e*10)/10).toString(),bn=(e,t,n=4)=>{if(!Number.isFinite(e)||!Number.isFinite(t))return[0,1];t-e<1e-9&&(--e,t+=1);let r=(t-e)/n,i=10**Math.floor(Math.log10(r)),a=r/i,o=(a<=1?1:a<=2?2:a<=2.5?2.5:a<=5?5:10)*i,s=Math.floor(e/o+1e-9)*o,c=Math.ceil(t/o-1e-9)*o,l=[];for(let e=s;e<=c+o/2;e+=o)l.push(Math.round(e/o)*o);return l},xn=e=>{let t=e.length>1?Math.abs(e[1]-e[0]):1;return t>=1?0:t>=.1?1:2},Sn=(e,t)=>{let n=0,r=e.length-1,i=-1;for(;n<=r;){let a=n+r>>1;e[a].t<=t?(i=a,n=a+1):r=a-1}return i},Cn=(e,t)=>{let n=Sn(e,t);return n<0?null:e[n].v},wn=(e,t,n,r)=>{if(e.length<=t*2)return e;let i=[],a=(r-n)/t,o=0;for(let r=0;r<t&&o<e.length;r++){let s=n+(r+1)*a,c=null,l=null;for(;o<e.length&&(e[o].t<s||r===t-1);){let t=e[o];t.v===null?(c&&i.push(...l&&l!==c?c.t<l.t?[c,l]:[l,c]:[c]),i.push(t),c=l=null):((!c||t.v<c.v)&&(c=t),(!l||t.v>l.v)&&(l=t)),o++}c&&i.push(...l&&l!==c?c.t<l.t?[c,l]:[l,c]:[c])}return i},Tn=(e,t,n)=>{let r=[36e5,72e5,108e5,216e5,432e5,864e5,1728e5,6048e5].find(r=>(t-e)/r<=n)??6048e5,i=[],a=new Date(e);if(r<864e5){let n=r/an;for(a.setMinutes(0,0,0);a.getTime()<e||a.getHours()%n!==0;)a.setHours(a.getHours()+1);for(;a.getTime()<=t;a.setHours(a.getHours()+n))i.push(a.getTime())}else for(a.setHours(0,0,0,0),a.getTime()<e&&a.setDate(a.getDate()+1);a.getTime()<=t;a.setDate(a.getDate()+r/on))i.push(a.getTime());return{ticks:i,step:r}},En=class extends O{static{this.properties={heading:{},description:{},locale:{},dark:{type:Boolean,reflect:!0},loading:{type:Boolean},format:{attribute:!1},unit:{},_width:{state:!0},_showTable:{state:!0},_cursor:{state:!0},_kbd:{state:!0}}}constructor(){super(),this._raf=0,this.heading=``,this.description=``,this.locale=`en`,this.dark=!1,this.loading=!1,this.unit=``,this.format=e=>e===null?`—`:String(e),this._width=0,this._showTable=!1,this._cursor=null,this._kbd=!1}connectedCallback(){super.connectedCallback(),this._ro=new ResizeObserver(e=>{let t=Math.floor(e[0]?.contentRect.width??0);t<=0||Math.abs(t-this._width)<2||(cancelAnimationFrame(this._raf),this._raf=requestAnimationFrame(()=>this._width=t))}),this._ro.observe(this)}disconnectedCallback(){super.disconnectedCallback(),this._ro?.disconnect(),this._ro=void 0,cancelAnimationFrame(this._raf)}get _w(){return Math.max(260,this._width||600)}_dateFmt(e){try{return new Intl.DateTimeFormat(this.locale,e)}catch{return new Intl.DateTimeFormat(void 0,e)}}_num(e,t){try{return new Intl.NumberFormat(this.locale,{minimumFractionDigits:t,maximumFractionDigits:t}).format(e)}catch{return e.toFixed(t)}}_svgX(e){let t=e.currentTarget.getBoundingClientRect();return t.width?(e.clientX-t.left)*this._w/t.width:0}_onKey(e,t){let n={ArrowLeft:-1,ArrowRight:1,ArrowDown:-1,ArrowUp:1,Home:`home`,End:`end`};if(e.key===`Escape`){this._cursor=null;return}let r=n[e.key];r!==void 0&&(e.preventDefault(),this._kbd=!0,t(r))}render(){let e=this._hasData();return x`<figure aria-busy=${this.loading?`true`:`false`}>
      <figcaption>
        <div class="head">
          <h3 id="title">${this.heading}</h3>
          ${e?x`<button
                class="btn small"
                type="button"
                aria-expanded=${this._showTable?`true`:`false`}
                aria-controls="table"
                @click=${()=>this._showTable=!this._showTable}
              >
                ${this._showTable?`Hide table`:`Show table`}
              </button>`:w}
        </div>
        ${e?this._renderLegend():w}
      </figcaption>
      <div class="plot ${this.loading?`loading`:``}">
        ${e?this._renderPlot():x`<p class="empty muted">
              ${this.loading?`Loading…`:`Nothing recorded for this period.`}
            </p>`}
      </div>
      <p class="visually-hidden" aria-live="polite">${this._kbd?this._cursorText():``}</p>
      <div id="table" class="table-wrap" role="region" tabindex="0" aria-labelledby="title" ?hidden=${!e||!this._showTable}>
        ${e&&this._showTable?this._renderTable():w}
      </div>
    </figure>`}static{this.styles=[P,o`
      :host {
        display: block;
        min-inline-size: 0;
        /* Categorical slots, light surface (validated: all pairs pass CVD / normal-vision). */
        --c1: #2a78d6;
        --c2: #eb6834;
        --c3: #1baf7a;
        --c-violet: #6250d6;
        --grid: color-mix(in srgb, var(--_fg) 10%, transparent);
        --axis: color-mix(in srgb, var(--_fg) 28%, transparent);
      }
      :host([dark]) {
        --c1: #3987e5;
        --c2: #d95926;
        --c3: #199e70;
        --c-violet: #9085e9;
      }
      figure {
        margin: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      h3 {
        font-size: 1rem;
      }
      .btn.small {
        min-block-size: 36px;
        padding-inline: 0.8em;
        font-size: 0.875rem;
      }
      .chart-legend {
        display: flex;
        flex-wrap: wrap;
        gap: 4px 16px;
        margin: 4px 0 0;
        padding: 0;
        list-style: none;
        font-size: 0.8125rem;
        color: var(--_fg2);
      }
      .chart-legend li {
        display: inline-flex;
        align-items: center;
        gap: 6px;
      }
      .key-line {
        inline-size: 14px;
        block-size: 2px;
        border-radius: 1px;
      }
      .key-rect {
        inline-size: 12px;
        block-size: 12px;
        border-radius: 3px;
      }
      .plot {
        position: relative;
        transition: opacity 150ms;
      }
      .plot.loading {
        opacity: 0.5;
      }
      svg.chart {
        display: block;
        inline-size: 100%;
        overflow: visible;
        touch-action: pan-y;
        font-family: inherit;
      }
      .empty {
        display: grid;
        place-items: center;
        min-block-size: ${J+q.top+q.bottom}px;
        margin: 0;
        font-size: 0.875rem;
      }
      .grid line {
        stroke: var(--grid);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .axis-line {
        stroke: var(--axis);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .tick {
        fill: var(--_fg2);
        font-size: 11px;
        font-variant-numeric: tabular-nums;
      }
      .s1 { --c: var(--c1); }
      .s2 { --c: var(--c2); }
      .s3 { --c: var(--c3); }
      .line {
        fill: none;
        stroke: var(--c);
        stroke-width: 2;
        stroke-linejoin: round;
        stroke-linecap: round;
      }
      .area {
        fill: var(--c);
        opacity: 0.1;
      }
      .dot {
        fill: var(--c);
        stroke: var(--_card);
        stroke-width: 2;
      }
      .band-neutral {
        fill: color-mix(in srgb, var(--_fg) 9%, transparent);
      }
      .band-violet {
        fill: color-mix(in srgb, var(--c-violet) 18%, transparent);
      }
      .cross {
        stroke: var(--_fg2);
        stroke-width: 1;
        shape-rendering: crispEdges;
      }
      .bar {
        fill: var(--c1);
      }
      .bar.hover {
        fill: color-mix(in srgb, var(--c1) 75%, var(--_card));
      }
      .bar-label {
        fill: var(--_fg);
        font-size: 11px;
        font-variant-numeric: tabular-nums;
      }
      .tip {
        position: absolute;
        inset-block-start: 0;
        z-index: 1;
        pointer-events: none;
        min-inline-size: 9rem;
        max-inline-size: 15rem;
        padding: 8px 10px;
        border-radius: 8px;
        background: var(--_card);
        color: var(--_fg);
        border: 1px solid var(--_divider);
        box-shadow: 0 2px 8px rgb(0 0 0 / 0.18);
        font-size: 0.8125rem;
      }
      .tip p {
        margin: 0;
      }
      .tip .when {
        color: var(--_fg2);
        margin-block-end: 4px;
      }
      .tip .row {
        display: flex;
        align-items: center;
        gap: 6px;
      }
      .tip strong {
        font-variant-numeric: tabular-nums;
      }
      .tip .lbl {
        color: var(--_fg2);
      }
      .table-wrap {
        overflow: auto;
        max-block-size: 320px;
        border: 1px solid var(--_divider);
        border-radius: 8px;
      }
      .table-wrap[hidden] {
        display: none;
      }
      table {
        border-collapse: separate;
        border-spacing: 0;
        inline-size: 100%;
        font-size: 0.875rem;
        font-variant-numeric: tabular-nums;
      }
      caption {
        text-align: start;
        padding: 8px 10px;
        color: var(--_fg2);
      }
      thead th {
        position: sticky;
        inset-block-start: 0;
        background: var(--_card);
        z-index: 1;
      }
      th,
      td {
        text-align: end;
        padding: 6px 10px;
        border-block-end: 1px solid var(--_divider);
        white-space: nowrap;
      }
      th:first-child,
      td:first-child {
        text-align: start;
      }
      tbody th {
        font-weight: 400;
      }
    `]}},Dn=class extends En{static{this.properties={...En.properties,start:{attribute:!1},end:{attribute:!1},series:{attribute:!1},bands:{attribute:!1},domain:{attribute:!1},zeroLine:{type:Boolean},tableStep:{attribute:!1}}}constructor(){super(),this.start=Date.now()-on,this.end=Date.now(),this.series=[],this.bands=[],this.domain=null,this.zeroLine=!1,this.tableStep=an}willUpdate(e){(e.has(`start`)||e.has(`end`))&&this._cursor!==null&&(this._cursor=yn(this._cursor,this.start,this.end))}_hasData(){return this.series.some(e=>e.points.some(e=>e.v!==null))}get _plotW(){return this._w-q.left-q.right}_x(e){return q.left+(e-this.start)/(this.end-this.start||1)*this._plotW}_yDomain(){let e=1/0,t=-1/0;for(let n of this.series)for(let r of n.points)r.v===null||r.t>this.end||(e=Math.min(e,r.v),t=Math.max(t,r.v));return this.domain&&(e=Math.min(e,this.domain[0]),t=Math.max(t,this.domain[1])),this.zeroLine&&(e=Math.min(e,0),t=Math.max(t,0)),Number.isFinite(e)?bn(e,t,4):[0,1]}_runs(e,t){let n=wn(e.points,Math.max(50,Math.floor(this._plotW)),this.start,this.end),r=[],i=null,a=0;for(let o of n){if(o.t>this.end)break;if(o.v===null){i&&i.push([this._x(o.t),a]),i=null;continue}let n=this._x(o.t),s=t(o.v);i?(e.step&&i.push([n,a]),i.push([n,s])):(i=[[n,s]],r.push(i)),a=s}return i&&i.push([this._x(this.end),a]),r}_renderLegend(){return this.series.length<2&&!this.bands.length?w:x`<ul class="chart-legend" aria-label="Legend">
      ${this.series.map(e=>x`<li class="s${e.slot}">
          <span class=${e.area?`key-rect`:`key-line`} style="background: var(--c)"></span>${e.label}
        </li>`)}
      ${this.bands.map(e=>x`<li><span class="key-rect band-${e.tone}-bg"></span>${e.label}</li>`)}
    </ul>`}_moveCursor(e){let t=(this.end-this.start)/48;this._cursor=e===`home`?this.start:e===`end`?this.end:yn((this._cursor??this.end)+e*t,this.start,this.end)}_when(e){let t=this.end-this.start>on*1.5;return this._dateFmt(t?{weekday:`short`,day:`numeric`,hour:`2-digit`,minute:`2-digit`}:{hour:`2-digit`,minute:`2-digit`}).format(e)}_cursorText(){if(this._cursor===null)return``;let e=this._cursor,t=this.series.map(t=>`${t.label} ${this.format(Cn(t.points,e))}`);for(let n of this.bands)n.intervals.some(([t,n])=>e>=t&&e<n)&&t.push(n.label);return`${this._when(e)}: ${t.join(`, `)}`}_renderTip(){if(this._cursor===null)return w;let e=this._cursor,t=this._x(e)/this._w*100,n=t>55,r=this.bands.filter(t=>t.intervals.some(([t,n])=>e>=t&&e<n));return x`<div
      class="tip"
      aria-hidden="true"
      style=${n?`inset-inline-end: ${100-t+2}%`:`inset-inline-start: ${t+2}%`}
    >
      <p class="when">${this._when(e)}</p>
      ${this.series.map(t=>x`<p class="row s${t.slot}">
          <span class="key-line" style="background: var(--c)"></span>
          <strong>${this.format(Cn(t.points,e))}</strong>
          <span class="lbl">${t.label}</span>
        </p>`)}
      ${r.map(e=>x`<p class="row"><span class="key-rect band-${e.tone}-bg"></span><span class="lbl">${e.label}</span></p>`)}
    </div>`}_renderPlot(){let e=this._w,t=J+q.top+q.bottom,n=this._yDomain(),r=n[0],i=n[n.length-1],a=e=>q.top+J-(e-r)/(i-r||1)*J,o=xn(n),{ticks:s,step:c}=Tn(this.start,this.end,Math.max(2,Math.floor(this._plotW/72))),l=c<864e5?this._dateFmt({hour:`2-digit`,minute:`2-digit`}):this._dateFmt({weekday:`short`,day:`numeric`}),u=a(yn(0,r,i)),d=this._cursor===null?null:this._x(this._cursor),f=q.top+J;return x`<div
        class="plot-inner"
        tabindex="0"
        role="group"
        aria-label=${`${this.heading}. Use the arrow keys to read values.`}
        @keydown=${e=>this._onKey(e,e=>this._moveCursor(e))}
        @blur=${()=>{this._kbd=!1,this._cursor=null}}
      >
        <svg
          class="chart"
          viewBox="0 0 ${e} ${t}"
          width=${e}
          height=${t}
          role="img"
          aria-labelledby="svg-title svg-desc"
          @pointermove=${t=>{let n=yn(this._svgX(t),q.left,e-q.right);this._kbd=!1,this._cursor=this.start+(n-q.left)/this._plotW*(this.end-this.start)}}
          @pointerleave=${()=>{this._kbd||(this._cursor=null)}}
        >
          ${S`<title id="svg-title">${this.heading}</title>
          <desc id="svg-desc">${this.description}</desc>
          <g class="bands">
            ${this.bands.flatMap(e=>e.intervals.filter(([e,t])=>t>this.start&&e<this.end).map(([t,n])=>{let r=this._x(Math.max(t,this.start)),i=this._x(Math.min(n,this.end));return S`<rect class="band-${e.tone}" x=${Y(r)} y=${q.top} width=${Y(Math.max(1,i-r))} height=${J}></rect>`}))}
          </g>
          <g class="grid">
            ${n.map(t=>S`<line x1=${q.left} x2=${e-q.right} y1=${Y(a(t))} y2=${Y(a(t))}></line>`)}
          </g>
          ${n.map(e=>S`<text class="tick" x=${q.left-6} y=${Y(a(e))} dy="0.32em" text-anchor="end">${this._num(e,o)}</text>`)}
          ${this.unit?S`<text class="tick" x=${q.left-6} y=${q.top-12} text-anchor="end">${this.unit}</text>`:w}
          ${this.zeroLine&&r<0&&i>0?S`<line class="axis-line" x1=${q.left} x2=${e-q.right} y1=${Y(a(0))} y2=${Y(a(0))}></line>`:w}
          <line class="axis-line" x1=${q.left} x2=${e-q.right} y1=${f} y2=${f}></line>
          ${s.map(t=>{let n=this._x(t),r=n<q.left+24?`start`:n>e-q.right-24?`end`:`middle`;return S`<text class="tick" x=${Y(n)} y=${f+16} text-anchor=${r}>${l.format(t)}</text>`})}
          ${this.series.map(e=>{let t=this._runs(e,a),n=t.map(e=>`M${e.map(([e,t])=>`${Y(e)},${Y(t)}`).join(`L`)}`).join(``),r=e.area?t.map(e=>`M${Y(e[0][0])},${Y(u)}L${e.map(([e,t])=>`${Y(e)},${Y(t)}`).join(`L`)}L${Y(e[e.length-1][0])},${Y(u)}Z`).join(``):``;return S`<g class="s${e.slot}">
              ${r?S`<path class="area" d=${r}></path>`:w}
              <path class="line" d=${n}></path>
            </g>`})}
          ${d===null?w:S`<line class="cross" x1=${Y(d)} x2=${Y(d)} y1=${q.top} y2=${f}></line>
              ${this.series.map(e=>{let t=Cn(e.points,this._cursor);return t===null?w:S`<circle class="dot s${e.slot}" cx=${Y(d)} cy=${Y(a(t))} r="4"></circle>`})}`}`}
        </svg>
      </div>
      ${this._renderTip()}`}_renderTable(){let e=this.tableStep;for(;(this.end-this.start)/e>vn;)e*=2;let t=[],n=new Date(this.start);n.setMinutes(0,0,0);let r=Math.max(1,Math.round(e/an));for(;n.getTime()<this.start||r<24&&n.getHours()%r!==0;)n.setHours(n.getHours()+1);for(;n.getTime()<=this.end;n.setHours(n.getHours()+r))t.push(n.getTime());return x`<table>
      <caption>${this.heading}${this.unit?` (${this.unit})`:``}, value in force at each time</caption>
      <thead>
        <tr>
          <th scope="col">Time</th>
          ${this.series.map(e=>x`<th scope="col">${e.label}</th>`)}
          ${this.bands.map(e=>x`<th scope="col">${e.label}</th>`)}
        </tr>
      </thead>
      <tbody>
        ${t.map(e=>x`<tr>
            <th scope="row">${this._when(e)}</th>
            ${this.series.map(t=>x`<td>${this.format(Cn(t.points,e))}</td>`)}
            ${this.bands.map(t=>x`<td>${t.intervals.some(([t,n])=>e>=t&&e<n)?`Yes`:`No`}</td>`)}
          </tr>`)}
      </tbody>
    </table>`}static{this.styles=[...En.styles,o`
      .band-neutral-bg {
        background: color-mix(in srgb, var(--_fg) 14%, transparent);
      }
      .band-violet-bg {
        background: color-mix(in srgb, var(--c-violet) 35%, transparent);
      }
      .plot-inner {
        border-radius: 4px;
      }
      .plot-inner:focus-visible {
        outline: 3px solid var(--_focus);
        outline-offset: 2px;
      }
    `]}},On=class extends En{static{this.properties={...En.properties,bars:{attribute:!1}}}constructor(){super(),this.bars=[]}_hasData(){return this.bars.some(e=>e.v!==null)}_renderLegend(){return w}_day(e,t=!1){return this._dateFmt(t?{weekday:`short`,day:`numeric`,month:`short`}:this.bars.length>10?{day:`numeric`}:{weekday:`short`}).format(e)}_cursorText(){let e=this._cursor===null?void 0:this.bars[this._cursor];return e?`${this._day(e.t,!0)}: ${this.format(e.v)}`:``}_moveCursor(e){let t=this.bars.length;t&&(this._cursor=e===`home`?0:e===`end`?t-1:yn((this._cursor??t-1)+e,0,t-1))}_renderPlot(){let e=this._w,t=J+q.top+q.bottom,n=Math.max(1,this.bars.length),r=e-q.left-q.right,i=this.bars.map(e=>e.v??0),a=bn(Math.min(0,...i),Math.max(...i,0)||1,4),o=a[0],s=a[a.length-1],c=e=>q.top+J-(e-o)/(s-o||1)*J,l=xn(a),u=r/n,d=Math.max(2,Math.min(24,u-2)),f=c(0),ee=q.top+J,te=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(r/44)))),p=-1;this.bars.forEach((e,t)=>{e.v!==null&&(p<0||e.v>(this.bars[p].v??-1/0))&&(p=t)});let m=this._cursor,ne=(e,t)=>{let n=c(t),r=f-n;if(r<=.5)return``;let i=Math.min(4,d/2,r);return`M${Y(e)},${Y(f)}V${Y(n+i)}Q${Y(e)},${Y(n)} ${Y(e+i)},${Y(n)}H${Y(e+d-i)}Q${Y(e+d)},${Y(n)} ${Y(e+d)},${Y(n+i)}V${Y(f)}Z`},re=m===null?void 0:this.bars[m],h=m===null?0:(q.left+u*(m+.5))/e*100;return x`<div
        class="plot-inner"
        tabindex="0"
        role="group"
        aria-label=${`${this.heading}. Use the arrow keys to read values.`}
        @keydown=${e=>this._onKey(e,e=>this._moveCursor(e))}
        @blur=${()=>{this._kbd=!1,this._cursor=null}}
      >
        <svg
          class="chart"
          viewBox="0 0 ${e} ${t}"
          width=${e}
          height=${t}
          role="img"
          aria-labelledby="svg-title svg-desc"
          @pointermove=${e=>{let t=Math.floor((this._svgX(e)-q.left)/u);this._kbd=!1,this._cursor=t>=0&&t<n?t:null}}
          @pointerleave=${()=>{this._kbd||(this._cursor=null)}}
        >
          ${S`<title id="svg-title">${this.heading}</title>
          <desc id="svg-desc">${this.description}</desc>
          <g class="grid">
            ${a.map(t=>S`<line x1=${q.left} x2=${e-q.right} y1=${Y(c(t))} y2=${Y(c(t))}></line>`)}
          </g>
          ${a.map(e=>S`<text class="tick" x=${q.left-6} y=${Y(c(e))} dy="0.32em" text-anchor="end">${this._num(e,l)}</text>`)}
          ${this.unit?S`<text class="tick" x=${q.left-6} y=${q.top-12} text-anchor="end">${this.unit}</text>`:w}
          ${this.bars.map((e,t)=>{let r=q.left+u*t+(u-d)/2;return S`${e.v===null?w:S`<path class="bar ${m===t?`hover`:``}" d=${ne(r,e.v)}></path>`}
              ${t%te===0||t===n-1?S`<text class="tick" x=${Y(r+d/2)} y=${ee+16} text-anchor="middle">${this._day(e.t)}</text>`:w}`})}
          ${p>=0&&u>=28?S`<text class="bar-label" x=${Y(q.left+u*(p+.5))} y=${Y(c(this.bars[p].v)-6)} text-anchor="middle">${this.format(this.bars[p].v)}</text>`:w}
          <line class="axis-line" x1=${q.left} x2=${e-q.right} y1=${Y(f)} y2=${Y(f)}></line>`}
        </svg>
      </div>
      ${re?x`<div
            class="tip"
            aria-hidden="true"
            style=${h>55?`inset-inline-end: ${100-h+3}%`:`inset-inline-start: ${h+3}%`}
          >
            <p class="when">${this._day(re.t,!0)}</p>
            <p><strong>${this.format(re.v)}</strong></p>
          </div>`:w}`}_renderTable(){return x`<table>
      <caption>${this.heading}${this.unit?` (${this.unit})`:``} per day</caption>
      <thead>
        <tr><th scope="col">Day</th><th scope="col">${this.heading}</th></tr>
      </thead>
      <tbody>
        ${this.bars.map(e=>x`<tr><th scope="row">${this._day(e.t,!0)}</th><td>${this.format(e.v)}</td></tr>`)}
      </tbody>
    </table>`}};customElements.get(`adlar-time-chart`)||customElements.define(`adlar-time-chart`,Dn),customElements.get(`adlar-bar-chart`)||customElements.define(`adlar-bar-chart`,On);var kn=[{value:`24h`,label:`24 hours`,ms:on,tableStep:an},{value:`7d`,label:`7 days`,ms:7*on,tableStep:6*an}],An=[7,30],jn=3e5,Mn={low:{label:`Low`,help:`Fewer than 3 heat-ups measured yet; pre-heat uses the default 1.0 °C per hour.`},medium:{label:`Medium`,help:`Learned from 3 to 9 heat-ups.`},high:{label:`High`,help:`Learned from 10 or more heat-ups.`}},X=e=>kn.find(t=>t.value===e)??kn[0],Nn=e=>e.s===`on`,Pn=e=>e.a?.hvac_action===`heating`,Fn=e=>e.a?.preheat_active===!0||e.a?.effective_mode===`preheat`,In=e=>{let t=e.minutes_late;if(t==null||!Number.isFinite(t))return`Not reached within 2 hours`;let n=Math.round(t);return n===0?`On time`:n>0?`${n} min late`:`${-n} min early`},Ln=(e,t)=>t?.rate_c_per_h===null||t?.rate_c_per_h===void 0?`—`:`${z(e,t.rate_c_per_h,1)} °C/h`,Rn=(e,t)=>{let n=L(t?.start_at),r=L(t?.for_change_at);return t?.active?r?`Pre-heating for comfort at ${H(e,r)}`:`Pre-heating now`:n&&r?`Pre-heat from ${H(e,n)} for comfort at ${H(e,r)}`:``},zn=(e,t,n,r,i)=>x`<fieldset class="segments">
  <legend class="seg-legend">${t}</legend>
  <div class="seg-row">
    ${n.map(t=>x`<label class="seg">
        <input
          type="radio"
          name=${e}
          .checked=${t.value===r}
          @change=${()=>i(t.value)}
        />
        <span>${t.label}</span>
      </label>`)}
  </div>
</fieldset>`,Bn=o`
  :host {
    display: flex;
    flex-direction: column;
    gap: 16px;
    container-type: inline-size;
  }
  h2 {
    font-size: 1.25rem;
  }
  .card > h2,
  .card > h3 {
    margin-block-end: 8px;
  }
  .page-head {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .page-head a {
    color: var(--_fg2);
  }
  .filters {
    display: flex;
    flex-wrap: wrap;
    gap: 12px 24px;
    align-items: flex-end;
  }
  .segments {
    border: none;
    padding: 0;
    margin: 0;
  }
  .seg-legend {
    padding: 0;
    font-size: 0.875rem;
    color: var(--_fg2);
    font-weight: 400;
    margin-block-end: 4px;
  }
  .seg-row {
    display: inline-flex;
    border: 1px solid var(--_divider);
    border-radius: 20px;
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
    padding: 0.45em 1em;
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
  .charts {
    display: grid;
    gap: 16px;
    grid-template-columns: minmax(0, 1fr);
  }
  @container (min-width: 900px) {
    .charts.two {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
  .note {
    margin: 0;
    font-size: 0.875rem;
  }
  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 9rem), 1fr));
    gap: 12px;
    margin: 0 0 12px;
  }
  .tiles div {
    min-inline-size: 0;
  }
  .tiles dt {
    color: var(--_fg2);
    font-size: 0.875rem;
  }
  .tiles dd {
    margin: 0;
    font-size: 1.5rem;
    font-weight: 500;
  }
  .table-wrap {
    overflow: auto;
    border: 1px solid var(--_divider);
    border-radius: 8px;
  }
  table {
    border-collapse: separate;
    border-spacing: 0;
    inline-size: 100%;
    font-size: 0.875rem;
  }
  caption {
    text-align: start;
    padding: 8px 10px;
    color: var(--_fg2);
  }
  th,
  td {
    text-align: start;
    padding: 8px 10px;
    border-block-end: 1px solid var(--_divider);
    white-space: nowrap;
  }
  td.num,
  th.num {
    text-align: end;
    font-variant-numeric: tabular-nums;
  }
  thead th {
    font-weight: 500;
    color: var(--_fg2);
  }
  tbody th {
    font-weight: 500;
  }
  tbody th a {
    color: var(--_accent);
  }
  .points {
    margin-block-start: 12px;
  }
  .points summary {
    cursor: pointer;
    min-block-size: 32px;
    font-weight: 500;
  }
  .row-actions {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    align-items: center;
    margin-block-start: 12px;
  }
  .row-actions p {
    margin: 0;
  }
`,Vn=class extends O{constructor(){super(),this._key=``,this._seq=0,this._tempFmt=e=>V(this.hass,e),this._pctFmt=e=>z(this.hass,e,0,`%`),this.status=null,this.isAdmin=!1,this.basePath=``}connectedCallback(){super.connectedCallback(),this._timer=setInterval(()=>{this._key&&document.visibilityState===`visible`&&this._load()},jn)}disconnectedCallback(){super.disconnectedCallback(),clearInterval(this._timer),this._timer=void 0,this._key=``}updated(){if(!this.hass)return;let e=this._loadKey();e&&e!==this._key&&(this._key=e,this._load())}get _dark(){return this.hass.themes?.darkMode??!1}_nav(e,t){e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),F(this,`hub-navigate`,{path:t}))}},Hn=class extends Vn{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},roomId:{attribute:!1},_range:{state:!0},_hist:{state:!0},_loading:{state:!0},_histError:{state:!0},_insights:{state:!0},_resetting:{state:!0}}}constructor(){super(),this._insightsFor=``,this.roomId=``,this._range=`24h`,this._hist=null,this._loading=!1,this._histError=``,this._insights=null,this._resetting=!1}get _rs(){return this.status?.rooms.find(e=>e.id===this.roomId)}willUpdate(e){e.has(`roomId`)&&this._insightsFor!==this.roomId&&(this._hist=null,this._insights=null)}updated(){super.updated(),this.hass&&this.roomId&&this._insightsFor!==this.roomId&&(this._insightsFor=this.roomId,this._loadInsights())}_loadKey(){let e=this._rs?.entities;return!this.roomId||!this.status?``:[this.roomId,this._range,e?.climate,e?.valve,e?.calling].join(`|`)}async _loadInsights(){let e=this.roomId;try{let t=await Et(this.hass,this.entryId,e);e===this.roomId&&(this._insights=t)}catch{e===this.roomId&&(this._insights=null)}}async _load(){let e=this._rs?.entities,t=++this._seq,n=X(this._range),r=Date.now(),i=r-n.ms,a=e?.climate??null,o=e?.valve??null,s=e?.calling??null;if(!a&&!o)this._hist=null,this._loading=!1;else{this._loading=!0;try{let[e,n]=await Promise.all([a?K(this.hass,[a],new Date(i),new Date(r),!0):Promise.resolve({}),K(this.hass,[o,s].filter(e=>!!e),new Date(i),new Date(r),!1)]);if(t!==this._seq)return;let c=a?e[a]:void 0;this._hist={start:i,end:r,temp:dn(c,`current_temperature`,i),target:dn(c,`temperature`,i),calling:s?fn(n[s],Nn,i,r):fn(c,Pn,i,r),preheat:fn(c,Fn,i,r),valve:o?un(n[o],i):null},this._histError=``}catch(e){t===this._seq&&(this._histError=M(e))}finally{t===this._seq&&(this._loading=!1)}}}async _reset(){this.renderRoot.querySelector(`#confirm-reset`)?.close(),this._resetting=!0;try{await Dt(this.hass,this.entryId,this.roomId),await this._loadInsights()}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._resetting=!1}}_renderCharts(e){let t=this._hist,n=this._rs?.entities,r=X(this._range);if(!n?.climate&&!n?.valve)return x`<p class="note muted">
        History is not available for this room yet (no room entities reported by the hub).
      </p>`;if(this._histError)return x`<p class="note muted">History could not be loaded: ${this._histError}</p>`;let i=t?.start??Date.now()-r.ms,a=t?.end??Date.now(),o=[{key:`temp`,label:`Temperature`,slot:1,points:t?.temp??[]},{key:`target`,label:`Target`,slot:2,points:t?.target??[],step:!0}],s=[{key:`calling`,label:`Calling for heat`,tone:`neutral`,intervals:t?.calling??[]},{key:`preheat`,label:`Pre-heat`,tone:`violet`,intervals:t?.preheat??[]}],c=R(this.hass);return x`<div class="charts">
      ${n.climate?x`<adlar-time-chart
            class="card"
            heading="Temperature and target"
            description=${`Line chart of the temperature in ${e} and its target over the last ${r.label}. Shaded where the room called for heat (grey) or pre-heated (violet).`}
            .unit=${B(this.hass)}
            .locale=${c}
            ?dark=${this._dark}
            ?loading=${this._loading}
            .start=${i}
            .end=${a}
            .series=${o}
            .bands=${s}
            .tableStep=${r.tableStep}
            .format=${this._tempFmt}
          ></adlar-time-chart>`:w}
      ${n.valve?x`<adlar-time-chart
            class="card"
            heading="Valve opening"
            description=${`Area chart of the most-open radiator valve in ${e} over the last ${r.label}, 0 to 100 percent.`}
            unit="%"
            .locale=${c}
            ?dark=${this._dark}
            ?loading=${this._loading}
            .start=${i}
            .end=${a}
            .series=${[{key:`valve`,label:`Valve`,slot:1,points:t?.valve??[],area:!0}]}
            .domain=${[0,100]}
            .tableStep=${r.tableStep}
            .format=${this._pctFmt}
          ></adlar-time-chart>`:w}
    </div>`}_renderLearning(e,t){let n=this._insights?.learning??e?.learning??null,r=n?Mn[n.confidence]:null,i=Rn(this.hass,e?.preheat),a=this.config.settings.preheat_enabled;return x`<section class="card" aria-labelledby="learn-title">
      <h2 id="learn-title">Heat-up rate and pre-heat</h2>
      <dl class="tiles">
        <div><dt>Heat-up rate</dt><dd>${Ln(this.hass,n)}</dd></div>
        <div><dt>Confidence</dt><dd>${r?.label??`—`}</dd></div>
        <div><dt>Heat-ups measured</dt><dd>${n?n.samples:`—`}</dd></div>
      </dl>
      <p class="note muted">
        ${r?r.help:`Nothing learned yet.`} The rate is how fast ${t} warms while
        calling for heat, adjusted for the outdoor temperature.
      </p>
      <p class="note">
        ${a?i||`No pre-heat planned before the next comfort period.`:`Pre-heat is switched off in Settings.`}
      </p>
      ${this._renderPoints(n)}
      ${this.isAdmin?x`<div class="row-actions">
            <button
              class="btn danger"
              type="button"
              ?disabled=${this._resetting}
              @click=${()=>this.renderRoot.querySelector(`#confirm-reset`)?.showModal()}
            >
              ${this._resetting?`Resetting…`:`Reset learning`}
            </button>
          </div>
          <dialog id="confirm-reset" aria-labelledby="reset-title" aria-describedby="reset-desc">
            <h1 id="reset-title">Reset learning for ${t}?</h1>
            <p id="reset-desc">
              The learned heat-up rate is forgotten and pre-heat uses the default rate until the
              room has been measured again.
            </p>
            <div class="actions">
              <button class="btn" type="button" autofocus @click=${()=>this.renderRoot.querySelector(`#confirm-reset`)?.close()}>
                Cancel
              </button>
              <button class="btn danger" type="button" @click=${()=>void this._reset()}>
                Reset learning
              </button>
            </div>
          </dialog>`:w}
    </section>`}_renderPoints(e){let t=[...e?.points??[]].sort((e,t)=>(L(t.at)?.getTime()??0)-(L(e.at)?.getTime()??0));return t.length?x`<details class="points">
      <summary>Measured heat-ups (${t.length})</summary>
      <div class="table-wrap" role="region" tabindex="0" aria-labelledby="pts-caption">
        <table>
          <caption id="pts-caption">
            Each heat-up's rate and the indoor-outdoor difference when it started; colder weather
            (a larger difference) usually means a slower rate.
          </caption>
          <thead>
            <tr>
              <th scope="col">Started</th>
              <th scope="col" class="num">Indoor − outdoor</th>
              <th scope="col" class="num">Rate</th>
            </tr>
          </thead>
          <tbody>
            ${t.map(e=>x`<tr>
                <th scope="row">${H(this.hass,L(e.at))}</th>
                <td class="num">${z(this.hass,e.delta_t,1,`K`)}</td>
                <td class="num">${z(this.hass,e.rate_c_per_h,2)} °C/h</td>
              </tr>`)}
          </tbody>
        </table>
      </div>
    </details>`:w}_renderAccuracy(e){let t=[...this._insights?.accuracy??e?.accuracy??[]].sort((e,t)=>(L(t.change_at)?.getTime()??0)-(L(e.change_at)?.getTime()??0));return x`<section class="card" aria-labelledby="acc-title">
      <h2 id="acc-title">Pre-heat accuracy</h2>
      ${t.length?x`<div class="table-wrap" role="region" tabindex="0" aria-labelledby="acc-caption">
            <table>
              <caption id="acc-caption">
                Was the room at its comfort temperature when each comfort period started? Newest first.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Comfort period started</th>
                  <th scope="col">Comfort reached</th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody>
                ${t.map(e=>{let t=L(e.reached_at);return x`<tr>
                    <th scope="row">${H(this.hass,L(e.change_at))}</th>
                    <td>${t?Bt(this.hass,t):`—`}</td>
                    <td>${In(e)}</td>
                  </tr>`})}
              </tbody>
            </table>
          </div>`:x`<p class="note muted">
            Nothing recorded yet. An entry is added each time a comfort period starts.
          </p>`}
    </section>`}render(){let e=this.config.rooms.find(e=>e.id===this.roomId),t=this._rs,n=`${this.basePath}/insights`;if(!e)return x`<div class="card">
        <h2>Room not found</h2>
        <p class="muted">This room no longer exists.</p>
      </div>`;let r=t?.name??e.name;return x`
      <div class="page-head">
        <a class="icon-btn" href=${n} aria-label="Back to insights" @click=${e=>this._nav(e,n)}
          >${W(Ue)}</a
        >
        <h2>${r}: insights</h2>
      </div>
      <div class="filters">
        ${zn(`room-range`,`Period`,kn,this._range,e=>this._range=e)}
      </div>
      ${this._renderCharts(r)}
      ${this._renderLearning(t,r)}
      ${this._renderAccuracy(t)}
    `}static{this.styles=[P,Bn]}},Un=class extends Vn{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_range:{state:!0},_days:{state:!0},_hist:{state:!0},_daily:{state:!0},_loading:{state:!0},_dailyLoading:{state:!0},_histError:{state:!0},_dailyError:{state:!0},_resetting:{state:!0},_water:{state:!0},_waterLoading:{state:!0},_waterError:{state:!0}}}constructor(){super(),this._dailySeq=0,this._dailyKey=``,this._waterSeq=0,this._waterKey=``,this._range=`24h`,this._days=7,this._hist=null,this._daily=null,this._loading=!1,this._dailyLoading=!1,this._histError=``,this._dailyError=``,this._resetting=!1,this._water={},this._waterLoading=!1,this._waterError=``}_loadKey(){if(!this.status)return``;let e=this.status.entities;return[this._range,e?.demand,e?.flow_adjustment,e?.flow_temp,e?.return_temp,e?.outdoor_temp].join(`|`)}updated(){if(super.updated(),!this.hass||!this.status)return;let e=this.status.entities,t=[this._days,e?.energy_today,e?.cost_today].join(`|`);t!==this._dailyKey&&(this._dailyKey=t,this._loadDaily());let n=[this._range,this._days,...(this.status.water_heaters??[]).map(e=>[e.entry_id,e.entities.water_heater,e.entities.water_temp,e.entities.setpoint,e.entities.energy_today,e.entities.cost_today].join(`,`))].join(`|`);n!==this._waterKey&&(this._waterKey=n,this._loadWater())}async _loadWater(){let e=this.status?.water_heaters??[],t=++this._waterSeq;if(!e.length){this._water={};return}let n=X(this._range),r=new Date,i=r.getTime(),a=i-n.ms,o=hn(this._days,r),s=new Date(o[0].t),c=e=>e.filter(e=>!!e),l=c(e.map(e=>e.entities.water_heater)),u=c(e.flatMap(e=>e.entities.water_heater?[]:[e.entities.water_temp,e.entities.setpoint])),d=c(e.flatMap(e=>[e.entities.energy_today,e.entities.cost_today]));this._waterLoading=!0;try{let[n,c,f]=await Promise.all([K(this.hass,l,new Date(a),r,!0),K(this.hass,u,new Date(a),r,!1),sn(this.hass,d,s,r,`day`,[`change`,`max`])]),ee=d.filter(e=>!f[e]?.length),te=await K(this.hass,ee,s,r,!1);if(t!==this._waterSeq)return;let p=e=>e?f[e]?.length?gn(o,f[e]):_n(o,te[e]):null,m={};for(let t of e){let e=t.entities,r=e.water_heater?n[e.water_heater]:void 0;m[t.entry_id]={start:a,end:i,temp:e.water_heater?dn(r,`current_temperature`,a):e.water_temp?un(c[e.water_temp],a):[],setpoint:e.water_heater?dn(r,`temperature`,a):e.setpoint?un(c[e.setpoint],a):[],energy:p(e.energy_today),cost:p(e.cost_today)}}this._water=m,this._waterError=``}catch(e){t===this._waterSeq&&(this._waterError=M(e))}finally{t===this._waterSeq&&(this._waterLoading=!1)}}_renderWaterHeater(e){let t=this._water[e.entry_id],n=e.entities,r=X(this._range),i=R(this.hass),a=t?.start??Date.now()-r.ms,o=t?.end??Date.now(),s=hn(this._days),c=this._unitOf(n.energy_today,`kWh`),l=`water-${e.entry_id}`,u=!!(n.water_heater||n.water_temp),d=e=>x`<div class="card"><h3>${e}</h3><p class="note muted">No sensor for this yet.</p></div>`;return x`<section class="section" aria-labelledby=${l}>
      <h2 id=${l}>Hot water: ${e.title}</h2>
      ${this._waterError?x`<p class="note muted">History could not be loaded: ${this._waterError}</p>`:x`${u?x`<adlar-time-chart
                  class="card"
                  heading="Tank temperature and setpoint"
                  description=${`Line chart of the ${e.title} tank temperature and its setpoint over the last ${r.label}.`}
                  .unit=${B(this.hass)}
                  .locale=${i}
                  ?dark=${this._dark}
                  ?loading=${this._waterLoading}
                  .start=${a}
                  .end=${o}
                  .series=${[{key:`temp`,label:`Tank`,slot:1,points:t?.temp??[]},{key:`setpoint`,label:`Setpoint`,slot:2,points:t?.setpoint??[],step:!0}]}
                  .tableStep=${r.tableStep}
                  .format=${this._tempFmt}
                ></adlar-time-chart>`:d(`Tank temperature and setpoint`)}
            <div class="charts two">
              ${n.energy_today?x`<adlar-bar-chart
                    class="card"
                    heading="Energy per day"
                    description=${`Column chart of the ${e.title} energy use per day over the last ${this._days} days, in ${c}.`}
                    .unit=${c}
                    .locale=${i}
                    ?dark=${this._dark}
                    ?loading=${this._waterLoading}
                    .bars=${t?.energy??s}
                    .format=${e=>z(this.hass,e,1,c)}
                  ></adlar-bar-chart>`:d(`Energy per day`)}
              ${n.cost_today?x`<adlar-bar-chart
                    class="card"
                    heading="Cost per day"
                    description=${`Column chart of the ${e.title} energy cost per day over the last ${this._days} days.`}
                    .unit=${this.hass.config.currency??``}
                    .locale=${i}
                    ?dark=${this._dark}
                    ?loading=${this._waterLoading}
                    .bars=${t?.cost??s}
                    .format=${e=>zt(this.hass,e)}
                  ></adlar-bar-chart>`:d(`Cost per day`)}
            </div>`}
    </section>`}async _load(){let e=this.status?.entities,t=++this._seq,n=X(this._range),r=Date.now(),i=r-n.ms,a=[e?.demand,e?.flow_adjustment,e?.flow_temp,e?.return_temp,e?.outdoor_temp].filter(e=>!!e);if(!a.length)this._hist=null;else{this._loading=!0;try{let n=await K(this.hass,a,new Date(i),new Date(r),!1);if(t!==this._seq)return;let o=e=>e?un(n[e],i):[];this._hist={start:i,end:r,demand:o(e?.demand),adjustment:o(e?.flow_adjustment),flow:o(e?.flow_temp),ret:o(e?.return_temp),outdoor:o(e?.outdoor_temp)},this._histError=``}catch(e){t===this._seq&&(this._histError=M(e))}finally{t===this._seq&&(this._loading=!1)}}}async _loadDaily(){let e=this.status?.entities,t=++this._dailySeq,n=this._days,r=new Date,i=hn(n,r),a=new Date(i[0].t),o=[e?.energy_today,e?.cost_today].filter(e=>!!e);if(!o.length)this._daily=null;else{this._dailyLoading=!0;try{let n=await sn(this.hass,o,a,r,`day`,[`change`,`max`]),s=o.filter(e=>!n[e]?.length),c=s.length?await K(this.hass,s,a,r,!1):{};if(t!==this._dailySeq)return;let l=e=>e?n[e]?.length?gn(i,n[e]):_n(i,c[e]):null;this._daily={energy:l(e?.energy_today),cost:l(e?.cost_today)},this._dailyError=``}catch(e){t===this._dailySeq&&(this._dailyError=M(e))}finally{t===this._dailySeq&&(this._dailyLoading=!1)}}}async _resetAll(){this.renderRoot.querySelector(`#confirm-reset-all`)?.close(),this._resetting=!0;try{await Dt(this.hass,this.entryId)}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._resetting=!1}}_unitOf(e,t){let n=e?this.hass.states[e]?.attributes.unit_of_measurement:void 0;return typeof n==`string`&&n?n:t}_renderTrends(){let e=this.status?.entities,t=X(this._range),n=this._hist,r=n?.start??Date.now()-t.ms,i=n?.end??Date.now(),a=R(this.hass),o=B(this.hass),s=e=>x`<div class="card"><h3>${e}</h3><p class="note muted">No sensor for this yet.</p></div>`;if(this._histError)return x`<p class="note muted">History could not be loaded: ${this._histError}</p>`;let c=[];return e?.flow_temp&&c.push({key:`flow`,label:`Flow`,slot:2,points:n?.flow??[]}),e?.return_temp&&c.push({key:`return`,label:`Return`,slot:1,points:n?.ret??[]}),e?.outdoor_temp&&c.push({key:`outdoor`,label:`Outdoor`,slot:3,points:n?.outdoor??[]}),x`<div class="charts two">
      ${e?.demand?x`<adlar-time-chart
            class="card"
            heading="House heat demand"
            description=${`Area chart of the house heat demand over the last ${t.label}, 0 to 100 percent.`}
            unit="%"
            .locale=${a}
            ?dark=${this._dark}
            ?loading=${this._loading}
            .start=${r}
            .end=${i}
            .series=${[{key:`demand`,label:`Demand`,slot:1,points:n?.demand??[],area:!0}]}
            .domain=${[0,100]}
            .tableStep=${t.tableStep}
            .format=${this._pctFmt}
          ></adlar-time-chart>`:s(`House heat demand`)}
      ${e?.flow_adjustment?x`<adlar-time-chart
            class="card"
            heading="Flow temperature adjustment"
            description=${`Step chart of the hub's adjustment to the heat pump flow setpoint over the last ${t.label}; above zero raises the flow temperature.`}
            .unit=${o}
            .locale=${a}
            ?dark=${this._dark}
            ?loading=${this._loading}
            zeroLine
            .start=${r}
            .end=${i}
            .series=${[{key:`adj`,label:`Adjustment`,slot:1,points:n?.adjustment??[],step:!0}]}
            .tableStep=${t.tableStep}
            .format=${this._tempFmt}
          ></adlar-time-chart>`:s(`Flow temperature adjustment`)}
    </div>
    ${c.length?x`<adlar-time-chart
          class="card"
          heading="Heat pump temperatures"
          description=${`Line chart of the heat pump ${c.map(e=>e.label.toLowerCase()).join(`, `)} temperatures over the last ${t.label}.`}
          .unit=${o}
          .locale=${a}
          ?dark=${this._dark}
          ?loading=${this._loading}
          .start=${r}
          .end=${i}
          .series=${c}
          .tableStep=${t.tableStep}
          .format=${this._tempFmt}
        ></adlar-time-chart>`:s(`Heat pump temperatures`)}`}_renderDaily(){let e=this.status?.entities,t=this._daily,n=R(this.hass),r=hn(this._days),i=this._unitOf(e?.energy_today,`kWh`);if(this._dailyError)return x`<p class="note muted">Daily totals could not be loaded: ${this._dailyError}</p>`;let a=e=>x`<div class="card"><h3>${e}</h3><p class="note muted">No sensor for this yet.</p></div>`;return x`<div class="charts two">
      ${e?.energy_today?x`<adlar-bar-chart
            class="card"
            heading="Energy per day"
            description=${`Column chart of the heat pump's energy use per day over the last ${this._days} days, in ${i}.`}
            .unit=${i}
            .locale=${n}
            ?dark=${this._dark}
            ?loading=${this._dailyLoading}
            .bars=${t?.energy??r}
            .format=${e=>z(this.hass,e,1,i)}
          ></adlar-bar-chart>`:a(`Energy per day`)}
      ${e?.cost_today?x`<adlar-bar-chart
            class="card"
            heading="Cost per day"
            description=${`Column chart of the heat pump's energy cost per day over the last ${this._days} days.`}
            .unit=${this.hass.config.currency??``}
            .locale=${n}
            ?dark=${this._dark}
            ?loading=${this._dailyLoading}
            .bars=${t?.cost??r}
            .format=${e=>zt(this.hass,e)}
          ></adlar-bar-chart>`:a(`Cost per day`)}
    </div>`}_renderRooms(){let e=new Map((this.status?.rooms??[]).map(e=>[e.id,e]));return x`<section class="card" aria-labelledby="rooms-learn-title">
      <h2 id="rooms-learn-title">Rooms: learned heat-up rate</h2>
      ${this.config.rooms.length?x`<div class="table-wrap" role="region" tabindex="0" aria-labelledby="rooms-caption">
            <table>
              <caption id="rooms-caption">
                How fast each room warms while calling for heat, and how its last pre-heat went.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Room</th>
                  <th scope="col" class="num">Heat-up rate</th>
                  <th scope="col">Confidence</th>
                  <th scope="col" class="num">Heat-ups</th>
                  <th scope="col">Last pre-heat</th>
                </tr>
              </thead>
              <tbody>
                ${this.config.rooms.map(t=>{let n=e.get(t.id??``),r=n?.learning??null,i=[...n?.accuracy??[]].sort((e,t)=>(L(t.change_at)?.getTime()??0)-(L(e.change_at)?.getTime()??0))[0],a=`${this.basePath}/room/${encodeURIComponent(t.id??``)}/insights`;return x`<tr>
                    <th scope="row">
                      <a href=${a} @click=${e=>this._nav(e,a)}>${n?.name??t.name}</a>
                    </th>
                    <td class="num">${Ln(this.hass,r)}</td>
                    <td>${r?Mn[r.confidence]?.label??r.confidence:`—`}</td>
                    <td class="num">${r?r.samples:`—`}</td>
                    <td>${i?In(i):`—`}</td>
                  </tr>`})}
              </tbody>
            </table>
          </div>`:x`<p class="note muted">No rooms yet.</p>`}
      ${this.isAdmin&&this.config.rooms.length?x`<div class="row-actions">
            <button
              class="btn danger"
              type="button"
              ?disabled=${this._resetting}
              @click=${()=>this.renderRoot.querySelector(`#confirm-reset-all`)?.showModal()}
            >
              ${this._resetting?`Resetting…`:`Reset learning for all rooms`}
            </button>
          </div>
          <dialog id="confirm-reset-all" aria-labelledby="reset-all-title" aria-describedby="reset-all-desc">
            <h1 id="reset-all-title">Reset learning for all rooms?</h1>
            <p id="reset-all-desc">
              Every room's learned heat-up rate is forgotten; pre-heat uses the default rate until
              the rooms have been measured again.
            </p>
            <div class="actions">
              <button class="btn" type="button" autofocus @click=${()=>this.renderRoot.querySelector(`#confirm-reset-all`)?.close()}>
                Cancel
              </button>
              <button class="btn danger" type="button" @click=${()=>void this._resetAll()}>
                Reset all
              </button>
            </div>
          </dialog>`:w}
    </section>`}render(){let e=this.status?.entities,t=e?Object.values(e).filter(e=>!!e).map(e=>Gt(this.hass,e)):[];return x`
      <div class="page-head">
        ${W(Ge)}
        <h2>Insights</h2>
      </div>
      ${this.status&&!e?x`<p class="note muted">The heating hub does not report its sensors yet.</p>`:w}
      <section aria-labelledby="trend-title" class="section">
        <div class="filters">
          <h2 id="trend-title" class="visually-hidden">Trends</h2>
          ${zn(`house-range`,`Trends over the last`,kn,this._range,e=>this._range=e)}
        </div>
        ${this._renderTrends()}
      </section>
      <section aria-labelledby="daily-title" class="section">
        <div class="filters">
          <h2 id="daily-title" class="visually-hidden">Daily totals</h2>
          ${zn(`days`,`Daily totals for the last`,An.map(e=>({value:e,label:`${e} days`})),this._days,e=>this._days=e)}
        </div>
        ${this._renderDaily()}
      </section>
      ${(this.status?.water_heaters??[]).map(e=>this._renderWaterHeater(e))}
      ${this._renderRooms()}
      ${t.length?x`<p class="note muted">Data from Home Assistant's recorder: ${t.join(`, `)}.</p>`:w}
    `}static{this.styles=[P,Bn,o`
      .section {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }
      .page-head .icon {
        color: var(--_fg2);
      }
    `]}};customElements.get(`adlar-room-insights`)||customElements.define(`adlar-room-insights`,Hn),customElements.get(`adlar-hub-insights`)||customElements.define(`adlar-hub-insights`,Un);var Wn={comfort:`Comfort`,eco:`Eco`,off:`Off`,boost:`Boost`,window:`Window open`,away:`Away`,holiday:`Holiday`,override:`Override`,preheat:`Pre-heat`},Gn={eco:`Eco`,auto:`Auto`,boost:`Boost`},Kn={cheap:{label:`Cheap`,icon:it},normal:{label:`Normal`,icon:at},expensive:{label:`Expensive`,icon:ot}},qn=[{mode:`auto`,label:`Auto`},{mode:`comfort`,label:`Comfort`},{mode:`eco`,label:`Eco`},{mode:`off`,label:`Off`}],Jn=5,Yn=30,Xn=.5,Zn=800,Qn=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_pending:{state:!0},_busy:{state:!0},_holidayUntil:{state:!0}}}constructor(){super(),this._timers=new Map,this._inflight=new Set,this.status=null,this.isAdmin=!1,this.basePath=``,this._pending={},this._busy={},this._holidayUntil=``,nn(this)}disconnectedCallback(){super.disconnectedCallback();for(let[e,t]of this._timers)clearTimeout(t),this._commitTarget(e);this._timers.clear()}willUpdate(e){if(e.has(`status`)){let e=Object.keys(this._pending).filter(e=>!this._timers.has(e)&&!this._inflight.has(e));e.length&&this._dropPending(e)}}_dropPending(e){let t={...this._pending};for(let n of e)delete t[n];this._pending=t}_error(e){F(this,`hub-error`,{message:M(e)})}async _run(e,t){this._busy={...this._busy,[e]:!0};try{await t()}catch(e){this._error(e)}finally{let{[e]:t,...n}=this._busy;this._busy=n}}_heatPumpState(){let e=this.status?.heat_pump;return e?e.available===!1?`Unavailable`:e.power===!1?`Off`:e.defrost?`Defrosting`:e.compressor_running?`Heating`:e.power?`Idle`:`Unknown`:`Unknown`}_renderHouse(){let e=this.status,t=e?.heat_pump??null,n=e?.flow??null,r=this.config.rooms.find(t=>t.id===e?.demand_room_id)?.name,i=L(n?.next_step_at),a=this._heatPumpState(),o=e?.demand_pct??null;return x`<section class="card house" aria-labelledby="house-title">
      <div class="house-head">
        <div>
          <h2 id="house-title">House</h2>
          <p class="muted hp-state">
            ${t?.defrost?W(rt):t?.compressor_running?W(Ye):w}
            Heat pump: <strong>${a}</strong>${t?.mode?x` · ${t.mode}`:w}
          </p>
        </div>
        <div class="master">
          <span id="master-label">Heating hub</span>
          ${G({id:`master`,checked:this.config.enabled,disabled:!this.isAdmin||this._busy.master,labelledby:`master-label`,onChange:e=>this._run(`master`,async()=>{let t=await ht(this.hass,this.entryId,e);F(this,`config-changed`,{config:t})})})}
        </div>
      </div>

      <dl class="stats">
        <div><dt>Flow</dt><dd>${V(this.hass,t?.flow_temp)}</dd></div>
        <div><dt>Return</dt><dd>${V(this.hass,t?.return_temp)}</dd></div>
        <div><dt>Outdoor</dt><dd>${V(this.hass,t?.outdoor_temp)}</dd></div>
        <div>
          <dt>Setpoint</dt>
          <dd>
            ${V(this.hass,t?.setpoint)}
            ${n?.adjustment_c?x`<span class="muted small">(${Rt(this.hass,n.adjustment_c)})</span>`:w}
          </dd>
        </div>
        <div><dt>COP</dt><dd>${z(this.hass,t?.cop,2)}</dd></div>
        <div><dt>Power</dt><dd>${z(this.hass,t?.power_w,0,`W`)}</dd></div>
        <div><dt>Cost today</dt><dd>${zt(this.hass,t?.daily_cost)}</dd></div>
        <div>
          <dt>Demand</dt>
          <dd>${z(this.hass,o,0,`%`)}${r?x` <span class="muted small">· ${r}</span>`:w}</dd>
        </div>
      </dl>
      ${this._renderBar(o,`House heat demand`)}
      <p class="flow muted">
        Flow control: ${Xt(n?.reason)}${i?x` · next step ${Bt(this.hass,i)}`:w}
      </p>
      ${this._renderAway()}
    </section>`}_waterState(e){return e.available?e.power===!1?`Off`:e.defrost?`Defrosting`:e.compressor_running&&e.heater_running?`Heating (heat pump and heater)`:e.compressor_running?`Heating (heat pump)`:e.heater_running?`Heating (electric heater)`:e.power?`Idle`:`Unknown`:`Unavailable`}_renderWaterHeater(e){let t=`water-${e.entry_id}`,n=this._waterState(e),r=e.device_id?`/config/devices/device/${encodeURIComponent(e.device_id)}`:null,i=e.cop_last_cycle!==null||e.cop_7d!==null;return x`<section class="card water" aria-labelledby=${t}>
      <div class="house-head">
        <div>
          <h2 id=${t}>${W(st)} ${e.title}</h2>
          <p class="muted hp-state">
            ${e.defrost?W(rt):e.compressor_running?W(Ye):e.heater_running?W(Xe):w}
            Hot water: <strong>${n}</strong>
          </p>
        </div>
        <div class="chips">
          ${e.available&&e.power!==null?x`<span class="chip">${e.power?`On`:`Off`}</span>`:w}
          ${e.available&&e.work_mode?x`<span class="chip">${Gn[e.work_mode]??e.work_mode}</span>`:w}
          ${e.fault_active?x`<span class="chip fault">${W(He)} Compressor protection</span>`:w}
        </div>
      </div>
      <div class="water-temps">
        <div>
          <span class="visually-hidden">Tank temperature</span>
          <span class="big">${V(this.hass,e.water_temp)}</span>
        </div>
        <p class="muted">Setpoint ${V(this.hass,e.setpoint)}</p>
      </div>
      <dl class="stats">
        <div><dt>Power</dt><dd>${z(this.hass,e.power_w,0,`W`)}</dd></div>
        <div><dt>Energy today</dt><dd>${z(this.hass,e.energy_today_kwh,2,`kWh`)}</dd></div>
        <div><dt>Cost today</dt><dd>${zt(this.hass,e.cost_today)}</dd></div>
        ${i?x`<div>
              <dt>COP</dt>
              <dd>
                ${z(this.hass,e.cop_last_cycle,2)}
                <span class="muted small">last · ${z(this.hass,e.cop_7d,2)} 7 d</span>
              </dd>
            </div>`:w}
      </dl>
      ${e.fault_active&&e.fault?x`<p class="muted small">Last fault in the controller's log: ${e.fault}</p>`:w}
      <p class="water-foot muted small">
        ${e.model} · shown only; the heating hub does not control it.
        ${r?x`<a href=${r}>${W($e)} Open device</a>`:w}
      </p>
    </section>`}_renderWaterHeaters(){let e=this.status?.water_heaters??[];return e.length?x`${e.map(e=>this._renderWaterHeater(e))}`:w}_renderPresence(){let e=this.status?.presence;if(!e?.configured)return w;let t=L(e.away_since);return x`<span class="chip presence ${e.home?`home`:`away`}">
      ${W(e.home?Be:Ve)}
      ${e.home?`Someone home`:x`Away${t?x` since ${H(this.hass,t)}`:w}`}
    </span>`}_renderPrice(){let e=this.status?.price;if(!e?.enabled)return w;let t=e.level?Kn[e.level]:null;return x`<span class="chip price ${e.level??`unknown`}">
      ${t?W(t.icon):w}
      Electricity price: ${t?t.label:`unknown`}
    </span>`}_holiday(){let e=this.status?.holiday??this.config.holiday,t=L(e?.until??null);return{enabled:e?.enabled??!1,until:t?t.toISOString():null}}_applyHoliday(e,t){return this._run(`holiday`,async()=>{let n=await gt(this.hass,this.entryId,e,t);F(this,`config-changed`,{config:n})})}_holidayUntilChanged(e){let t=Wt(e.value),n=t!==null&&Date.parse(t)<=Date.now();e.setCustomValidity(n?`Choose a time in the future.`:``),e.setAttribute(`aria-invalid`,n?`true`:`false`),n?e.reportValidity():(this._holidayUntil=e.value,this._holiday().enabled&&this._applyHoliday(!0,t))}_renderAway(){let e=this._holiday(),t=e.enabled?Ut(L(e.until)):this._holidayUntil,n=!this.isAdmin||!!this._busy.holiday;return x`<div class="away">
      <div class="holiday">
        <div class="master">
          <span id="holiday-label">Holiday mode</span>
          ${G({id:`holiday`,checked:e.enabled,disabled:n,labelledby:`holiday-label`,onChange:e=>void this._applyHoliday(e,e?Wt(this._holidayUntil):null)})}
        </div>
        <div class="field until">
          <label for="holiday-until">Until <span class="muted">(optional)</span></label>
          <input
            id="holiday-until"
            type="datetime-local"
            .value=${It(t)}
            min=${Ut(new Date)}
            ?disabled=${n}
            aria-invalid="false"
            aria-describedby="holiday-help"
            @change=${e=>this._holidayUntilChanged(e.target)}
          />
        </div>
        <p id="holiday-help" class="hint">
          ${e.enabled?e.until?`All rooms are at the holiday temperature until ${H(this.hass,L(e.until))}.`:`All rooms are at the holiday temperature until you switch it off.`:`Keeps all rooms at the holiday (frost protection) temperature. Leave the end empty to switch it off yourself.`}
        </p>
      </div>
      <div class="chips">${this._renderPrice()}${this._renderPresence()}</div>
    </div>`}_renderBar(e,t){let n=e===null||!Number.isFinite(e)?null:Math.max(0,Math.min(100,e));return x`<div
      class="bar"
      role="meter"
      aria-label=${t}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow=${kt(n??void 0)}
      aria-valuetext=${n===null?`Unknown`:`${Math.round(n)}%`}
    >
      <div class="bar-fill" style="inline-size: ${n??0}%"></div>
    </div>`}_baseTarget(e,t){return t?.override?.target??t?.target??(e.mode===`eco`||t?.scheduled_mode===`eco`?e.eco_temp:e.comfort_temp)}_canAdjust(e,t){return this.isAdmin&&e.mode!==`off`&&![`off`,`window`,`holiday`].includes(t)}_nudge(e,t,n){if(!e.id)return;let r=e.id,i=this._pending[r]??this._baseTarget(e,t),a=Math.min(Yn,Math.max(Jn,Math.round((i+n)/Xn)*Xn));this._pending={...this._pending,[r]:a},clearTimeout(this._timers.get(r)),this._timers.set(r,setTimeout(()=>{this._timers.delete(r),this._commitTarget(r)},Zn))}async _commitTarget(e){let t=this._pending[e];if(t!==void 0){this._inflight.add(e);try{await vt(this.hass,this.entryId,e,{target:t,duration:this.config.settings.override_default})}catch(t){this._error(t),this._dropPending([e])}finally{this._inflight.delete(e)}}}_renderRoom(e,t){let n=e.id??``,r=`room-${n}`,i=t?.effective_mode??(e.mode===`auto`?`eco`:e.mode),a=this._pending[n],o=a??t?.target??null,s=i===`boost`,c=L(t?.boost_until),l=this._canAdjust(e,i),u=t?.name??e.name,d=`${this.basePath}/room/${encodeURIComponent(n)}`,f=`${d}/insights`;return x`<li class="card room" aria-labelledby=${r}>
      <div class="room-head">
        <h3 id=${r}>${u}</h3>
        <span class="chip mode-${i}">${Wn[i]??i}</span>
        ${e.follow_area?x`<span class="badge">From area</span>`:w}
        <span class="flags">
          ${t?.calling?x`<span class="calling">${W(Ye,`Calling for heat`)}</span>`:w}
          ${t?.window_open?x`<span class="window">${W(ct,`Window open`)}</span>`:w}
        </span>
        <a
          class="icon-btn insights"
          href=${f}
          aria-label=${`Insights for ${u}`}
          @click=${e=>this._navigateClick(e,f)}
          >${W(Ge)}</a
        >
        ${this.isAdmin?x`<a
              class="icon-btn edit"
              href=${d}
              aria-label=${`Edit ${u}`}
              @click=${e=>this._navigateClick(e,d)}
              >${W(et)}</a
            >`:w}
      </div>

      <div class="temps">
        <div class="current">
          <span class="visually-hidden">Current temperature</span>
          <span class="big">${V(this.hass,t?.temperature)}</span>
        </div>
        <div class="target" role="group" aria-label=${`Target temperature for ${u}`}>
          <button
            class="icon-btn"
            type="button"
            aria-label="Lower target"
            ?disabled=${!l||(o??Jn)<=Jn}
            @click=${()=>this._nudge(e,t,-.5)}
          >
            ${W(Qe)}
          </button>
          <output aria-live="polite" class=${a===void 0?``:`pending`}>
            <span class="visually-hidden">Target</span>
            ${a===void 0&&(i===`off`||i===`window`)?`Off`:V(this.hass,o)}
          </output>
          <button
            class="icon-btn"
            type="button"
            aria-label="Raise target"
            ?disabled=${!l||(o??Yn)>=Yn}
            @click=${()=>this._nudge(e,t,Xn)}
          >
            ${W(tt)}
          </button>
        </div>
      </div>

      ${this._renderSchedule(e,t,u)}
      ${this._renderBar(t?.valve_pct??null,`Valve opening in ${u}`)}
      <p class="muted small valve-text">
        Valve ${z(this.hass,t?.valve_pct,0,`%`)}
        ${t?.deficit?x` · ${z(this.hass,t.deficit,1,`K`)} below target`:w}
      </p>

      <div class="room-actions">
        <fieldset class="modes" ?disabled=${!this.isAdmin||this._busy[`mode-${n}`]}>
          <legend class="visually-hidden">Mode for ${u}</legend>
          ${qn.map(({mode:t,label:r})=>x`<label class="seg">
              <input
                type="radio"
                name=${`mode-${n}`}
                value=${t}
                .checked=${It(e.mode===t)}
                @change=${()=>this._run(`mode-${n}`,async()=>{await St(this.hass,this.entryId,n,t),F(this,`room-saved`,{room:{...e,mode:t}})})}
              />
              <span>${r}</span>
            </label>`)}
        </fieldset>
        <button
          class="btn boost"
          type="button"
          aria-pressed=${s?`true`:`false`}
          ?disabled=${!this.isAdmin||this._busy[`boost-${n}`]||e.mode===`off`}
          @click=${()=>this._run(`boost-${n}`,()=>xt(this.hass,this.entryId,n,s?0:void 0))}
        >
          ${W(nt)}
          ${s?x`Boost${c?x` until ${Bt(this.hass,c)}`:w}`:`Boost`}
        </button>
      </div>
    </li>`}_renderSchedule(e,t,n){let r=e.id??``,i=t?.override??null,a=t?.next_change??null,o=Rn(this.hass,t?.preheat),s=t?.price_adjust_c??0,c=s&&Number.isFinite(s)?s:0;if(!i&&!a&&!o&&!c)return w;let l=L(i?.until),u=i?.target!==null&&i?.target!==void 0?V(this.hass,i.target):i?.mode?Wn[i.mode]??i.mode:``;return x`<div class="sched-lines small">
      ${i?x`<p class="override">
            <span
              >Override${u?x` ${u}`:w}
              ${l?x`until ${H(this.hass,l)}`:`until cleared`}</span
            >
            ${this.isAdmin?x`<button
                  class="icon-btn clear"
                  type="button"
                  aria-label=${`Clear override in ${n}`}
                  ?disabled=${this._busy[`ov-${r}`]}
                  @click=${()=>this._run(`ov-${r}`,async()=>{this._dropPending([r]),await yt(this.hass,this.entryId,r)})}
                >
                  ${W(Ke)}
                </button>`:w}
          </p>`:w}
      ${a?x`<p class="muted">
            ${t?.scheduled_mode?x`Schedule: ${Wn[t.scheduled_mode]} · `:w}Next:
            ${Wn[a.mode]??a.mode} at ${H(this.hass,L(a.at))}
          </p>`:w}
      ${o?x`<p class="preheat">${o}</p>`:w}
      ${c?x`<p class="muted">
            Price adjustment ${Rt(this.hass,c)}
            (${c>0?`cheap hour`:`expensive hour`})
          </p>`:w}
    </div>`}_navigateClick(e,t){e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),F(this,`hub-navigate`,{path:t}))}_renderWarnings(){let e=this.status?.warnings??[];if(!e.length)return w;let t=e=>this.config.rooms.find(t=>t.id===e)?.name;return x`<section class="banner" aria-labelledby="warn-title">
      <div>
        <h2 id="warn-title" class="banner-title">
          ${e.length===1?`1 warning`:`${e.length} warnings`}
        </h2>
        <ul>
          ${e.map(e=>x`<li>${Jt(this.hass,e,t(e.room_id))}</li>`)}
        </ul>
      </div>
    </section>`}render(){let e=new Map((this.status?.rooms??[]).map(e=>[e.id,e])),t=`${this.basePath}/room/new`;return x`
      ${this._renderWarnings()}
      ${this.config.enabled?w:x`<p class="banner" role="note">
            The heating hub is off: rooms and the heat pump are not being controlled.
          </p>`}
      ${this._renderHouse()}
      ${this._renderWaterHeaters()}
      <div class="rooms-head">
        <h2 id="rooms-title">Rooms</h2>
        ${this.isAdmin?x`<a
              class="btn primary"
              href=${t}
              @click=${e=>this._navigateClick(e,t)}
              >${W(tt)} Add room</a
            >`:w}
      </div>
      ${this.config.rooms.length?x`<ul class="rooms" aria-labelledby="rooms-title">
            ${this.config.rooms.map(t=>this._renderRoom(t,e.get(t.id??``)))}
          </ul>`:this.config.settings.auto_rooms?x`<div class="card empty">
              <p>No areas with radiator valves found.</p>
              <p class="muted">
                Put your radiator valves (TRVs) in Home Assistant areas and the hub creates a room
                for every area automatically, or add a room manually.
              </p>
            </div>`:x`<div class="card empty">
              <p>No rooms yet.</p>
              <p class="muted">
                Add a room, pick its Home Assistant area and the radiator valves (TRVs) in it. The
                hub then controls those valves and steers the heat pump's flow temperature from the
                rooms' real demand.
              </p>
            </div>`}
    `}static{this.styles=[P,o`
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
        flex-wrap: wrap;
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
      .edit,
      .insights {
        color: var(--_fg2);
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
      .chip.mode-preheat {
        background: color-mix(in srgb, #6250d6 22%, transparent);
      }
      .chip.mode-window,
      .chip.mode-override {
        background: color-mix(in srgb, var(--_accent) 18%, transparent);
      }
      .chip.mode-away,
      .chip.mode-holiday,
      .chip.presence.away {
        background: color-mix(in srgb, var(--_warn) 22%, transparent);
      }
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
      }
      .chip.price.cheap {
        background: color-mix(in srgb, var(--_ok) 20%, transparent);
      }
      .chip.price.expensive {
        background: color-mix(in srgb, var(--_warn) 26%, transparent);
      }
      .preheat {
        color: var(--_fg);
        font-weight: 500;
      }
      .chip.presence,
      .chip.price {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        font-size: 0.875rem;
        padding: 4px 10px;
      }
      .away {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-start;
        justify-content: space-between;
        gap: 12px;
        margin-block-start: 12px;
        padding-block-start: 12px;
        border-block-start: 1px solid var(--_divider);
      }
      .holiday {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-end;
        gap: 8px 16px;
        flex: 1 1 20rem;
      }
      .holiday .until {
        inline-size: min(100%, 15rem);
      }
      .holiday .hint {
        margin: 0;
        flex-basis: 100%;
      }
      .sched-lines p {
        margin: 0;
      }
      .override {
        display: flex;
        align-items: center;
        gap: 4px;
        color: var(--_accent);
        font-weight: 500;
      }
      .override .clear {
        inline-size: 32px;
        block-size: 32px;
        color: var(--_fg2);
      }
      .override .clear .icon {
        inline-size: 18px;
        block-size: 18px;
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
      .water h2 {
        font-size: 1.25rem;
        display: flex;
        align-items: center;
        gap: 8px;
        overflow-wrap: anywhere;
      }
      .water h2 .icon {
        color: var(--_accent);
      }
      .water-temps {
        display: flex;
        align-items: baseline;
        flex-wrap: wrap;
        gap: 4px 16px;
        margin-block-start: 12px;
      }
      .water-temps p {
        margin: 0;
      }
      .water .stats {
        margin-block-end: 8px;
      }
      .water p.small {
        margin: 4px 0 0;
      }
      .water-foot {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 12px;
      }
      .water-foot a {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        min-block-size: 44px;
        color: var(--_accent);
      }
      .chip.fault {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        background: color-mix(in srgb, var(--_warn) 26%, transparent);
      }
    `]}};customElements.get(`adlar-hub-overview`)||customElements.define(`adlar-hub-overview`,Qn);var Z=1440,Q=e=>{let t=/^(\d{2}):(\d{2})$/.exec(e);if(!t)return NaN;let n=Number(t[1]),r=Number(t[2]);return n>24||r>59||n===24&&r!==0?NaN:n*60+r},$n=e=>{let t=Math.max(0,Math.min(Z,Math.round(e)));return`${String(Math.floor(t/60)).padStart(2,`0`)}:${String(t%60).padStart(2,`0`)}`},er=()=>Object.fromEntries(k.map(e=>[e,[]])),tr=e=>Object.fromEntries(k.map(t=>[t,(e[t]??[]).map(e=>({...e}))])),$=(e,t,n=`long`)=>new Intl.DateTimeFormat(e,{weekday:n,timeZone:`UTC`}).format(new Date(Date.UTC(2024,0,1+k.indexOf(t)))),nr=e=>{let t=e.map(e=>{let t=Q(e.start),n=Q(e.end);return Number.isNaN(t)||t>=Z?{field:`start`,message:`Enter a start time.`}:Number.isNaN(n)?{field:`end`,message:`Enter an end time.`}:n<=t?{field:`end`,message:`The end must be after the start.`}:null}),n=e.map((e,t)=>({i:t,s:Q(e.start),e:Q(e.end)})).filter(e=>t[e.i]===null).sort((e,t)=>e.s-t.s);for(let r=1;r<n.length;r++){let i=n[r-1],a=n[r];a.s<i.e&&(t[a.i]={field:`start`,message:`Overlaps the period ${e[i.i].start}–${e[i.i].end}.`})}return e.length>6&&(t[6]??={field:`start`,message:`At most 6 periods per day.`}),t},rr=e=>k.every(t=>nr(e[t]).every(e=>e===null)),ir=e=>Object.fromEntries(k.map(t=>[t,[...e[t]].sort((e,t)=>Q(e.start)-Q(t.start)).map(e=>({...e}))])),ar=e=>{if(e.length>=6)return null;let t=e.map(e=>Q(e.end)).filter(e=>!Number.isNaN(e)),n=t.length?Math.max(...t):360;return n>=Z?null:{start:$n(n),end:$n(Math.min(Z,n+120))}},or=e=>k.every(t=>!e[t]?.length),sr=e=>x`<div class="day-bar" aria-hidden="true">
    ${e.map(e=>{let t=Q(e.start),n=Q(e.end);return Number.isNaN(t)||Number.isNaN(n)||n<=t?w:x`<span
        class="period"
        style="inset-inline-start:${t/Z*100}%;inline-size:${(n-t)/Z*100}%"
      ></span>`})}
  </div>`,cr=()=>x`<div class="hour-scale" aria-hidden="true">
    ${[0,6,12,18,24].map(e=>x`<span style="inset-inline-start:${e/24*100}%">${String(e).padStart(2,`0`)}</span>`)}
  </div>`,lr=[{value:`auto`,label:`Auto`,help:`Follow the week schedule: comfort inside its periods, eco outside.`},{value:`comfort`,label:`Comfort`,help:`Always the comfort temperature.`},{value:`eco`,label:`Eco`,help:`Always the eco temperature.`},{value:`off`,label:`Off`,help:`No heating in this room (valves closed).`}],ur=(e,t)=>JSON.stringify(e)===JSON.stringify(t),dr=[{domain:`climate`}],fr=[{domain:`sensor`,device_class:[`temperature`]}],pr=[{domain:`binary_sensor`,device_class:[`window`,`door`,`opening`]}],mr=[{domain:`number`,unit:`%`},{domain:`sensor`,unit:`%`}],hr=()=>({name:``,area_id:null,trvs:[],temperature_sensor:null,valve_entities:{},window_sensors:[],comfort_temp:21,eco_temp:18,mode:`comfort`,weight:1,trv_compensation:!0,schedule:er(),use_presence:!0,follow_area:!1,auto_created:!1,area_name:null}),gr=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},roomId:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_room:{state:!0},_saving:{state:!0},_message:{state:!0},_notFound:{state:!0},_followNote:{state:!0}}}constructor(){super(),this._loadedFor=void 0,this._base=null,this._suggestSeq=0,this.status=null,this.roomId=null,this.isAdmin=!1,this.basePath=``,this._room=hr(),this._saving=!1,this._message=``,this._notFound=!1,this._followNote=``,nn(this)}willUpdate(e){if((e.has(`roomId`)||e.has(`config`))&&this._loadedFor!==this.roomId){if(this.roomId===null)this._room=hr(),this._notFound=!1,this._loadedFor=null;else if(this.config){let e=this.config.rooms.find(e=>e.id===this.roomId);this._notFound=!e,e&&(this._room=structuredClone(e)),this._base=e??null,this._loadedFor=this.roomId}this._message=``,this._followNote=``}else if(e.has(`config`)&&this.roomId!==null&&this.config){let e=this.config.rooms.find(e=>e.id===this.roomId);e?this._base&&!ur(e,this._base)&&ur(this._room,this._base)&&(this._room=structuredClone(e),this._base=e):this._notFound=!0}}get _dirty(){return this._base!==null&&!ur(this._room,this._base)}get _isNew(){return this.roomId===null}_patch(e){this._room={...this._room,...e}}_ownClimates(){return Object.values(this.hass.entities??{}).filter(e=>e.platform===`adlar_heatpump`&&e.entity_id.startsWith(`climate.`)).map(e=>e.entity_id)}_takenTrvs(){return new Set((this.config?.rooms??[]).filter(e=>e.id!==this._room.id).flatMap(e=>e.trvs))}_areaDevices(e){let t=this._takenTrvs(),n=e.trvs.filter(e=>!t.has(e)),r=this._room.temperature_sensor;return{trvs:n,temperature_sensor:r&&e.temperature_sensors.includes(r)?r:e.temperature_sensors[0]??null,window_sensors:e.window_sensors,valve_entities:Object.fromEntries(Object.entries(e.valve_entities).filter(([e])=>n.includes(e)))}}async _loadAreaDevices(e){let t=++this._suggestSeq;try{let n=await Ct(this.hass,this.entryId,e);if(t!==this._suggestSeq||!this._room.follow_area)return;this._patch(this._areaDevices(n))}catch(e){F(this,`hub-error`,{message:M(e)})}}_setFollow(e){this._followNote=``,this._patch({follow_area:e}),e&&this._room.area_id&&this._loadAreaDevices(this._room.area_id)}_patchDevices(e){let t=this._room;Object.keys(e).some(n=>!ur(e[n],t[n]))&&(t.follow_area?(this._followNote=`You changed a device, so this room no longer follows its area. Switch Follow area on again to use the area's devices.`,this._patch({...e,follow_area:!1})):this._patch(e))}async _areaChanged(e){if(this._patch(e?{area_id:e}:{area_id:null,follow_area:!1}),!e)return;if(this._room.follow_area){await this._loadAreaDevices(e);return}let t=++this._suggestSeq;try{let n=await Ct(this.hass,this.entryId,e);if(t!==this._suggestSeq)return;let r=this._room,i={},a=[];r.name.trim()||(i.name=U(this.hass,e)),!r.trvs.length&&n.trvs.length&&(i.trvs=n.trvs,a.push(`${n.trvs.length} radiator valve${n.trvs.length>1?`s`:``}`)),!r.temperature_sensor&&n.temperature_sensors.length&&(i.temperature_sensor=n.temperature_sensors[0]??null,a.push(`a temperature sensor`)),!r.window_sensors.length&&n.window_sensors.length&&(i.window_sensors=n.window_sensors,a.push(`${n.window_sensors.length} window sensor${n.window_sensors.length>1?`s`:``}`)),!Object.keys(r.valve_entities).length&&Object.keys(n.valve_entities).length&&(i.valve_entities=n.valve_entities,a.push(`valve position entities`)),this._patch(i),this._message=a.length?`Filled in ${a.join(`, `)} from ${U(this.hass,e)}. Check them before saving.`:`No new devices found in ${U(this.hass,e)}.`}catch(e){F(this,`hub-error`,{message:M(e)})}}_setTrvs(e){let t=Object.fromEntries(Object.entries(this._room.valve_entities).filter(([t])=>e.includes(t)));this._patchDevices({trvs:e,valve_entities:t})}_setValve(e,t){let n={...this._room.valve_entities};t?n[e]=t:delete n[e],this._patchDevices({valve_entities:n})}_back(){F(this,`hub-navigate`,{path:this.basePath||`/`})}async _submit(e){e.preventDefault();let t=e.target;if(t.querySelector(`#eco`)?.setCustomValidity(this._room.eco_temp>this._room.comfort_temp?`Eco temperature should not be higher than the comfort temperature.`:``),!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e={...this._room,name:this._room.name.trim()};this._isNew&&delete e.id;let t=await _t(this.hass,this.entryId,e);F(this,`room-saved`,{room:t}),this._back()}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._saving=!1}}}_openDelete(){this.renderRoot.querySelector(`#confirm-delete`)?.showModal()}async _onDialogClose(e){let t=e.target,n=t.returnValue;if(t.returnValue=``,n===`delete`&&this.roomId){this._saving=!0;try{await bt(this.hass,this.entryId,this.roomId),F(this,`room-deleted`,{roomId:this.roomId}),this._back()}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._saving=!1}}}_renderTrvConflicts(){let e=(this.status?.rooms.find(e=>e.id===this.roomId)?.trvs??[]).filter(e=>e.conflict);return e.length?x`<div class="banner" role="note">
      <ul>
        ${e.map(e=>x`<li>
              ${e.name||Gt(this.hass,e.entity_id)} is also controlled by
              ${e.conflict}. Let only one integration control a radiator valve.
            </li>`)}
      </ul>
    </div>`:w}_renderFollow(){let e=this._room,t=!this.isAdmin||this._saving;return x`<div class="switch-row">
        <div>
          <span id="follow-label" class="label">Follow area</span>
          <p id="follow-help" class="hint">
            ${e.follow_area?`Devices come from the area ${U(this.hass,e.area_id)}. Radiator valves and sensors you add to or remove from the area in Home Assistant are picked up automatically.`:`The devices below are picked by hand. Switch on to use the area's devices and keep them in sync.`}
          </p>
        </div>
        ${G({id:`follow-area`,checked:e.follow_area,disabled:t,labelledby:`follow-label`,onChange:e=>this._setFollow(e)})}
      </div>
      ${this._followNote?x`<p class="banner" role="status">${this._followNote}</p>`:w}`}_renderNumber(e,t,n,r,i){return x`<div class="field">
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
        aria-describedby=${r.help?`${e}-help`:w}
        @input=${e=>{let t=e.target;t.setCustomValidity(``),t.value!==``&&!Number.isNaN(t.valueAsNumber)&&i(t.valueAsNumber)}}
      />
      ${r.help?x`<span id=${`${e}-help`} class="hint">${r.help}</span>`:w}
    </div>`}_renderSchedule(){let e=this._room,t=e.schedule??er(),n=R(this.hass),r=`${this.basePath}/schedule/${encodeURIComponent(e.id??``)}`,i=or(t)?`No comfort periods yet: in Auto mode this room stays at its eco temperature.`:k.map(e=>`${$(n,e,`short`)} ${t[e].length?t[e].map(e=>`${e.start}–${e.end}`).join(`, `):`eco`}`).join(`; `);return x`<section class="schedule" aria-labelledby="sched-head">
      <div class="sched-top">
        <h3 id="sched-head">Week schedule</h3>
        ${this._isNew?w:x`<a
              class="btn"
              href=${r}
              @click=${e=>{e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),F(this,`hub-navigate`,{path:r}))}}
              >${W(We)} Edit schedule</a
            >`}
      </div>
      ${or(t)?w:x`<div class="week" aria-hidden="true">
            ${cr()}
            ${k.map(e=>x`<div class="week-row">
                <span>${$(n,e,`short`)}</span>${sr(t[e])}
              </div>`)}
          </div>`}
      <p class="hint">${i}</p>
      ${this._isNew?x`<p class="hint">Save the room first to edit its schedule.</p>`:this._dirty?x`<p class="hint">Save this form before editing the schedule, or your changes are lost.</p>`:w}
    </section>`}render(){let e=x`<div class="head">
      <button class="icon-btn" type="button" aria-label="Back to overview" @click=${this._back}>
        ${W(Ue)}
      </button>
      <h2 id="editor-title">${this._isNew?`Add room`:`Edit ${this._room.name||`room`}`}</h2>
      ${this._room.follow_area?x`<span class="badge">From area</span>`:w}
    </div>`;if(this._notFound)return x`<div class="card">
        ${e}
        <p>This room no longer exists.</p>
      </div>`;let t=this._room,n=!this.isAdmin||this._saving,r=this.hass.config.unit_system?.temperature??`°C`;return x`<form class="card" aria-labelledby="editor-title" novalidate @submit=${this._submit}>
        ${e}
        ${this.isAdmin?w:x`<p class="banner" role="note">Only administrators can change rooms.</p>`}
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
          ${t.area_id?this._renderFollow():w}

          <adlar-picker
            kind="entity"
            label="Radiator valves (TRVs)"
            helper="Climate entities of the thermostatic radiator valves in this room."
            multiple
            .hass=${this.hass}
            .value=${t.trvs}
            .filters=${dr}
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
            .filters=${fr}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._patchDevices({temperature_sensor:e.detail.value})}
          ></adlar-picker>

          <adlar-picker
            kind="entity"
            label="Window and door sensors"
            helper="Heating pauses in this room while one of these is open."
            multiple
            .hass=${this.hass}
            .value=${t.window_sensors}
            .filters=${pr}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._patchDevices({window_sensors:e.detail.value})}
          ></adlar-picker>

          ${t.trvs.length?x`<details ?open=${Object.keys(t.valve_entities).length>0}>
                <summary>Valve position overrides (${Object.keys(t.valve_entities).length})</summary>
                <p class="hint">
                  The valve opening is detected automatically from the TRV (for example Zigbee2MQTT
                  or ZHA "pi_heating_demand" / "position"). Pick an entity only if detection fails.
                </p>
                ${t.trvs.map(e=>x`<adlar-picker
                    kind="entity"
                    label=${`Valve % for ${Gt(this.hass,e)}`}
                    .hass=${this.hass}
                    .value=${t.valve_entities[e]??null}
                    .filters=${mr}
                    .areaId=${t.area_id}
                    ?disabled=${n}
                    @value-changed=${t=>this._setValve(e,t.detail.value)}
                  ></adlar-picker>`)}
              </details>`:w}

          <fieldset>
            <legend>Temperatures</legend>
            <div class="grid three">
              ${this._renderNumber(`comfort`,`Comfort`,t.comfort_temp,{min:5,max:30,step:.5,unit:r},e=>this._patch({comfort_temp:e}))}
              ${this._renderNumber(`eco`,`Eco`,t.eco_temp,{min:5,max:30,step:.5,unit:r},e=>this._patch({eco_temp:e}))}
              ${this._renderNumber(`weight`,`Weight`,t.weight,{min:.1,max:5,step:.1,unit:`×`,help:`How much this room counts in the house demand and average.`},e=>this._patch({weight:e}))}
            </div>
          </fieldset>

          <fieldset>
            <legend>Mode</legend>
            ${lr.map(e=>x`<div class="radio">
                <input
                  id=${`mode-${e.value}`}
                  type="radio"
                  name="mode"
                  value=${e.value}
                  .checked=${t.mode===e.value}
                  aria-describedby=${`mode-${e.value}-help`}
                  @change=${()=>this._patch({mode:e.value})}
                />
                <div>
                  <label for=${`mode-${e.value}`}>${e.label}</label>
                  <p id=${`mode-${e.value}-help`} class="hint">${e.help}</p>
                </div>
              </div>`)}
          </fieldset>

          ${this._renderSchedule()}

          <div class="switch-row">
            <div>
              <span id="presence-label" class="label">Follow presence</span>
              <p id="presence-help" class="hint">
                Drop to the away temperature (Settings) when nobody is home. Needs presence
                entities in Settings.
              </p>
            </div>
            ${G({id:`use-presence`,checked:t.use_presence,disabled:n,labelledby:`presence-label`,onChange:e=>this._patch({use_presence:e})})}
          </div>

          <div class="switch-row">
            <div>
              <span id="comp-label" class="label">Sensor compensation</span>
              <p id="comp-help" class="hint">
                Offsets each valve's setpoint by the difference between its own reading and the room
                sensor, so the room (not the radiator) reaches the target.
              </p>
            </div>
            ${G({id:`compensation`,checked:t.trv_compensation,disabled:n,labelledby:`comp-label`,onChange:e=>this._patch({trv_compensation:e})})}
          </div>
        </fieldset>

        <div class="actions">
          ${!this._isNew&&this.isAdmin?x`<button class="btn danger" type="button" ?disabled=${this._saving} @click=${this._openDelete}>
                ${W(Je)} Delete room
              </button>`:w}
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
            changed.${t.area_id?` The area ${U(this.hass,t.area_id)} is marked "Don't manage", so no room is created for it again. You can manage it again in Settings.`:``}
          </p>
          <div class="actions">
            <button class="btn" value="cancel" autofocus>Cancel</button>
            <button class="btn danger" value="delete">Delete</button>
          </div>
        </form>
      </dialog>`}static{this.styles=[P,o`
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
      .radio {
        display: flex;
        gap: 0.75rem;
        align-items: flex-start;
        padding-block: 4px;
      }
      .radio input {
        margin-block-start: 0.2rem;
      }
      .radio label {
        font-weight: 500;
        cursor: pointer;
      }
      .radio p,
      .schedule p {
        margin: 0;
      }
      .schedule {
        display: flex;
        flex-direction: column;
        gap: 8px;
        border: 1px solid var(--_divider);
        border-radius: 8px;
        padding: 12px;
      }
      .sched-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .sched-top h3 {
        font-size: 1rem;
      }
      a.btn {
        text-decoration: none;
      }
      .week {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding-inline-start: 3rem;
      }
      .week-row {
        position: relative;
      }
      .week-row span {
        position: absolute;
        inset-inline-start: -3rem;
        inset-block-start: -0.3em;
        font-size: 0.75rem;
        color: var(--_fg2);
      }
    `]}};customElements.get(`adlar-room-editor`)||customElements.define(`adlar-room-editor`,gr);var _r=[{value:`valve_led`,label:`Valve-led`,help:`Raises the flow temperature when the most-open valve is fully open and its room is still cold; lowers it when all valves throttle. Needs valve position from the TRVs.`},{value:`deficit`,label:`Room deficit`,help:`Uses how far the rooms are below target (weighted) with the existing adaptive control. For TRVs that do not report a valve position.`},{value:`off`,label:`Off`,help:`The hub only drives the radiator valves; the heat pump setpoint is left alone.`}],vr=[{domain:`person`},{domain:`device_tracker`},{domain:`binary_sensor`,device_class:[`occupancy`,`presence`]}],yr=[{value:`next_change`,label:`Until the next schedule change (2 hours without a schedule)`},{value:`2h`,label:`2 hours`},{value:`4h`,label:`4 hours`},{value:`permanent`,label:`Until cleared`}],br=[{key:`away_temp`,label:`Away temperature`,unit:`°C`,min:5,max:30,step:.5,help:`Target for rooms that follow presence while nobody is home.`},{key:`away_delay_min`,label:`Away delay`,unit:`min`,min:0,max:1440,step:1,help:`Everyone must be gone this long before the house counts as away.`}],xr=[{key:`holiday_temp`,label:`Holiday temperature`,unit:`°C`,min:5,max:30,step:.5,help:`Frost protection target for all rooms while holiday mode is on.`}],Sr=[{key:`max_preheat_min`,label:`Longest pre-heat`,unit:`min`,min:0,max:360,step:5,help:`Never start heating earlier than this before a comfort period.`}],Cr=[{key:`price_preheat_c`,label:`Cheap-hour boost`,unit:`°C`,min:0,max:1,step:.1,help:`Added to rooms in comfort or pre-heat during cheap hours (never more than 1 °C above comfort).`},{key:`price_setback_c`,label:`Expensive-hour setback`,unit:`°C`,min:0,max:5,step:.1,help:`Taken off rooms in eco or away during expensive hours (never below 12 °C or the holiday temperature). Comfort periods are never reduced.`}],wr=[{title:`Flow temperature`,fields:[{key:`valve_target_pct`,label:`Valve target`,unit:`%`,min:30,max:100,step:1,help:`Aim to keep the most-open calling valve around this opening.`},{key:`flow_step_c`,label:`Flow step`,unit:`°C`,min:.1,max:5,step:.1,help:`Largest setpoint change per control step.`},{key:`control_interval_min`,label:`Control interval`,unit:`min`,min:1,max:60,step:1,help:`How often the flow temperature is re-evaluated.`}]},{title:`Heat pump protection`,fields:[{key:`min_run_min`,label:`Minimum run time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating off sooner than this after it started.`},{key:`min_off_min`,label:`Minimum off time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating back on sooner than this after it stopped.`}]},{title:`Windows`,fields:[{key:`window_open_delay_s`,label:`Window open delay`,unit:`s`,min:0,max:3600,step:1,help:`A window must stay open this long before the room's valves close.`},{key:`window_close_delay_s`,label:`Window close delay`,unit:`s`,min:0,max:3600,step:1,help:`Wait this long after the window closes before heating resumes.`}]},{title:`Boost`,fields:[{key:`boost_minutes`,label:`Boost length`,unit:`min`,min:5,max:480,step:5,help:`How long the Boost button lasts.`},{key:`boost_delta_c`,label:`Boost increase`,unit:`°C`,min:.5,max:5,step:.5,help:`Added to the room's target during a boost.`}]}],Tr=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_draft:{state:!0},_saving:{state:!0},_message:{state:!0},_areaBusy:{state:!0},_areaMessage:{state:!0}}}constructor(){super(),this.status=null,this.isAdmin=!1,this.basePath=``,this._draft=null,this._saving=!1,this._message=``,this._areaBusy=!1,this._areaMessage=``,nn(this)}async _syncAreas(){this._areaBusy=!0,this._areaMessage=``;try{let e=await wt(this.hass,this.entryId),t=[];e.created.length&&t.push(`${e.created.length} room${e.created.length>1?`s`:``} created`),e.removed.length&&t.push(`${e.removed.length} room${e.removed.length>1?`s`:``} removed`),this._areaMessage=t.length?`Synced: ${t.join(`, `)}.`:`Rooms are up to date with the areas.`,F(this,`config-changed`,{config:e.config})}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._areaBusy=!1}}async _setExcluded(e,t){this._areaBusy=!0,this._areaMessage=``;try{let n=await Tt(this.hass,this.entryId,e.area_id,t);this._areaMessage=t?`${e.name} is no longer managed.`:`${e.name} is managed again.`,F(this,`config-changed`,{config:n})}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._areaBusy=!1}}_renderAreas(){let e=this.config.settings.auto_rooms,t=this.status?.areas??[],n=!this.isAdmin||this._areaBusy,r=new Map(this.config.rooms.map(e=>[e.id??``,e]));return x`<section class="areas" aria-labelledby="areas-head">
      <div class="areas-top">
        <h3 id="areas-head">Areas</h3>
        <button
          class="btn"
          type="button"
          ?disabled=${n||!e}
          @click=${this._syncAreas}
        >
          ${this._areaBusy?`Working…`:`Sync now`}
        </button>
      </div>
      ${e?w:x`<p class="hint">Switch on and save the setting above to sync rooms with areas.</p>`}
      ${t.length?x`<ul class="area-list">
            ${t.map(e=>{let t=e.room_id?r.get(e.room_id):void 0,i=t?`${this.basePath}/room/${encodeURIComponent(e.room_id??``)}`:``,a=t!==void 0&&(t.follow_area||t.auto_created);return x`<li>
                <div class="area-name">
                  <span class="label">${e.name}</span>
                  <span class="hint">
                    ${e.trv_count===1?`1 radiator valve`:`${e.trv_count} radiator valves`}
                  </span>
                </div>
                <div class="area-state">
                  ${e.excluded?x`<span class="muted">Not managed</span>
                        <button
                          class="btn"
                          type="button"
                          ?disabled=${n}
                          @click=${()=>this._setExcluded(e,!1)}
                        >
                          Manage again
                        </button>`:x`${t?x`<a
                              href=${i}
                              @click=${e=>{e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),F(this,`hub-navigate`,{path:i}))}}
                              >${t.name}</a
                            >`:x`<span class="muted">No room yet</span>`}
                        ${a||!t?x`<button
                              class="btn"
                              type="button"
                              ?disabled=${n}
                              @click=${()=>this._setExcluded(e,!0)}
                            >
                              Don't manage
                            </button>`:w}`}
                </div>
              </li>`})}
          </ul>`:x`<p class="hint">
            No areas with radiator valves found. Put your radiator valves (TRVs) in Home Assistant
            areas.
          </p>`}
      <p role="status" class="muted">${this._areaMessage}</p>
    </section>`}get _settings(){return this._draft??this.config.settings}_set(e,t){this._draft={...this._settings,[e]:t},this._message=``}async _submit(e){e.preventDefault();let t=e.target;if(!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e=await mt(this.hass,this.entryId,this._settings);this._draft=null,this._message=`Settings saved.`,F(this,`config-changed`,{config:e})}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._saving=!1}}}_renderNumber(e){let t=`s-${e.key}`;return x`<div class="field">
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
    </div>`}render(){let e=this._settings;return x`<form class="card" aria-labelledby="settings-title" @submit=${this._submit} novalidate>
      <h2 id="settings-title">Settings</h2>
      ${this.isAdmin?w:x`<p class="banner" role="note">Only administrators can change these settings.</p>`}
      <fieldset class="plain" ?disabled=${!this.isAdmin||this._saving}>
        <fieldset>
          <legend>Rooms from areas</legend>
          <div class="toggle">
            <span id="auto-rooms-label">Create rooms from areas automatically</span>
            ${G({id:`auto-rooms`,checked:e.auto_rooms,disabled:!this.isAdmin||this._saving,labelledby:`auto-rooms-label`,onChange:e=>this._set(`auto_rooms`,e)})}
          </div>
          <p class="hint">
            Every Home Assistant area with a radiator valve (TRV) becomes a room. Its valves,
            temperature and window sensors come from the area and stay in sync when you move devices
            between areas. Temperatures, mode and schedule stay yours. Deleting such a room marks its
            area "Don't manage". Switching this off keeps the existing rooms as they are.
          </p>
          ${this._renderAreas()}
        </fieldset>

        <fieldset>
          <legend>Flow control</legend>
          ${_r.map(t=>x`<div class="radio">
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

        ${wr.map(e=>x`<fieldset>
            <legend>${e.title}</legend>
            <div class="grid">${e.fields.map(e=>this._renderNumber(e))}</div>
          </fieldset>`)}

        <fieldset>
          <legend>Presence</legend>
          <adlar-picker
            kind="entity"
            label="Presence entities"
            helper="People, device trackers or occupancy sensors. Someone is home when any of them is home or on (unavailable counts as home). Leave empty to switch presence off."
            multiple
            .hass=${this.hass}
            .value=${e.presence_entities}
            .filters=${vr}
            ?disabled=${!this.isAdmin||this._saving}
            @value-changed=${e=>this._set(`presence_entities`,e.detail.value)}
          ></adlar-picker>
          <div class="grid">${br.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Pre-heat</legend>
          <div class="toggle">
            <span id="preheat-label">Pre-heat before comfort periods</span>
            ${G({id:`preheat-enabled`,checked:e.preheat_enabled,disabled:!this.isAdmin||this._saving,labelledby:`preheat-label`,onChange:e=>this._set(`preheat_enabled`,e)})}
          </div>
          <p class="hint">
            Rooms in Auto start heating early, using their learned heat-up rate, so they reach the
            comfort temperature when the comfort period starts.
          </p>
          <div class="grid">${Sr.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Electricity price</legend>
          <div class="toggle">
            <span id="price-label">Price-aware heating</span>
            ${G({id:`price-aware`,checked:e.price_aware,disabled:!this.isAdmin||this._saving,labelledby:`price-label`,onChange:e=>this._set(`price_aware`,e)})}
          </div>
          <p class="hint">
            Uses the electricity prices of the heat pump's price settings: pre-heat may start in a
            cheaper hour, cheap hours add a little warmth and expensive hours lower eco and away
            rooms. Inactive while no price data is available.
          </p>
          <div class="grid">${Cr.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Holiday</legend>
          <div class="grid">${xr.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Manual changes (+/− and thermostat)</legend>
          <p class="hint">How long a target set with +/− or the room thermostat lasts.</p>
          ${yr.map(t=>x`<div class="radio">
              <input
                id=${`od-${t.value}`}
                type="radio"
                name="override_default"
                value=${t.value}
                .checked=${e.override_default===t.value}
                @change=${()=>this._set(`override_default`,t.value)}
              />
              <label for=${`od-${t.value}`}>${t.label}</label>
            </div>`)}
        </fieldset>
      </fieldset>
      <div class="actions">
        <p role="status" class="muted">${this._message}</p>
        ${this._draft?x`<button class="btn" type="button" @click=${()=>this._draft=null}>
              Discard changes
            </button>`:w}
        <button class="btn primary" type="submit" ?disabled=${!this.isAdmin||this._saving}>
          ${this._saving?`Saving…`:`Save settings`}
        </button>
      </div>
    </form>`}static{this.styles=[P,o`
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
      fieldset > p.hint {
        margin: 0 0 4px;
      }
      .toggle {
        display: flex;
        align-items: center;
        gap: 12px;
        min-block-size: 44px;
        font-weight: 500;
      }
      .toggle + p.hint {
        margin-block-end: 12px;
      }
      fieldset > adlar-picker {
        margin-block-end: 16px;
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
      .areas {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .areas-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        flex-wrap: wrap;
      }
      .areas-top h3 {
        font-size: 1rem;
      }
      .areas p {
        margin: 0;
      }
      .areas p[role="status"]:empty {
        display: none;
      }
      .area-list {
        list-style: none;
        margin: 0;
        padding: 0;
      }
      .area-list li {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 8px 16px;
        padding-block: 8px;
        border-block-start: 1px solid var(--_divider);
      }
      .area-name {
        display: flex;
        flex-direction: column;
      }
      .area-state {
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
      }
      .area-state a {
        color: var(--_accent);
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
    `]}};customElements.get(`adlar-hub-settings`)||customElements.define(`adlar-hub-settings`,Tr);var Er=(e,t)=>JSON.stringify(ir(e))===JSON.stringify(ir(t)),Dr=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},roomId:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_selected:{state:!0},_draft:{state:!0},_base:{state:!0},_touched:{state:!0},_submitted:{state:!0},_saving:{state:!0},_message:{state:!0},_copyFrom:{state:!0}}}constructor(){super(),this._routeFor=void 0,this.roomId=null,this.isAdmin=!1,this.basePath=``,this._selected=null,this._draft=er(),this._base=er(),this._touched=new Set,this._submitted=!1,this._saving=!1,this._message=``,this._copyFrom=null}get _room(){return this.config.rooms.find(e=>e.id===this._selected)}get _dirty(){return!Er(this._draft,this._base)}willUpdate(e){e.has(`roomId`)&&this._routeFor!==this.roomId?(this._routeFor=this.roomId,this._load(this.roomId??this.config?.rooms[0]?.id??null)):e.has(`config`)&&this.config&&(this._room?!Er(this._room.schedule,this._base)&&!this._dirty&&this._load(this._selected):this._load(this.config.rooms[0]?.id??null))}_load(e){this._selected=e;let t=this._room;this._base=tr(t?.schedule??er()),this._draft=tr(this._base),this._touched=new Set,this._submitted=!1,this._message=``}_lang(){return R(this.hass)}_setDay(e,t){this._draft={...this._draft,[e]:t},this._message=``}_edit(e,t,n,r){let i=n===`end`&&r===`00:00`?`24:00`:r;this._setDay(e,this._draft[e].map((e,r)=>r===t?{...e,[n]:i}:e))}async _add(e){let t=ar(this._draft[e]);t&&(this._setDay(e,[...this._draft[e],t]),this._message=`Period added to ${$(this._lang(),e)}.`,await this.updateComplete,this.renderRoot.querySelector(`#p-${e}-${this._draft[e].length-1}-start`)?.focus())}async _remove(e,t){let n=this._draft[e].filter((e,n)=>n!==t);this._setDay(e,n),this._touched=new Set(this._touched).add(e),this._message=`Period removed from ${$(this._lang(),e)}.`,await this.updateComplete;let r=Math.min(t,n.length-1);this.renderRoot.querySelector(r>=0?`#p-${e}-${r}-remove`:`#add-${e}`)?.focus()}_touch(e){this._touched.has(e)||(this._touched=new Set(this._touched).add(e))}_openCopyDay(e){this._copyFrom=e;let t=this.renderRoot.querySelector(`#copy-day`);t?.querySelector(`form`)?.reset(),t?.showModal()}_copyDay(e){let t=this._copyFrom,n=e.target;if(e.submitter?.value!==`copy`||!t)return;let r=new FormData(n).getAll(`day`);if(!r.length)return;let i={...this._draft};for(let e of r)i[e]=this._draft[t].map(e=>({...e}));this._draft=i;let a=this._lang();this._message=`Copied ${$(a,t)} to ${r.map(e=>$(a,e)).join(`, `)}. Save to apply.`}_openCopyRooms(){if(!this._validate())return;let e=this.renderRoot.querySelector(`#copy-rooms`);e?.querySelector(`form`)?.reset(),e?.showModal()}async _copyRooms(e){if(e.submitter?.value!==`copy`)return;let t=new FormData(e.target).getAll(`room`),n=ir(this._draft),r=[];this._saving=!0;try{for(let e of t){let t=this.config.rooms.find(t=>t.id===e);if(!t)continue;let i=await _t(this.hass,this.entryId,{...t,schedule:n});F(this,`room-saved`,{room:i}),r.push(i.name)}this._message=r.length?`Schedule copied to ${r.join(`, `)}.`:``}catch(e){this._message=r.length?`Schedule copied to ${r.join(`, `)} only.`:``,F(this,`hub-error`,{message:M(e)})}finally{this._saving=!1}}_validate(){return rr(this._draft)?!0:(this._submitted=!0,this._message=`Fix the highlighted periods first.`,this.updateComplete.then(()=>this.renderRoot.querySelector(`[aria-invalid="true"]`)?.focus()),!1)}async _submit(e){e.preventDefault();let t=this._room;if(t&&this._validate()){this._saving=!0;try{let e=await _t(this.hass,this.entryId,{...t,schedule:ir(this._draft)});F(this,`room-saved`,{room:e}),this._base=tr(e.schedule),this._draft=tr(e.schedule),this._touched=new Set,this._submitted=!1,this._message=`Schedule saved.`}catch(e){F(this,`hub-error`,{message:M(e)})}finally{this._saving=!1}}}async _useAuto(){let e=this._room;if(e?.id)try{await St(this.hass,this.entryId,e.id,`auto`),F(this,`room-saved`,{room:{...e,mode:`auto`}}),this._message=`${e.name} now follows its schedule.`}catch(e){F(this,`hub-error`,{message:M(e)})}}_selectRoom(e){let t=e.target;if(this._dirty&&!confirm(`Discard unsaved schedule changes?`)){t.value=this._selected??``;return}let n=t.value;this._load(n),this._routeFor=n,F(this,`hub-navigate`,{path:`${this.basePath}/schedule/${encodeURIComponent(n)}`,keepFocus:!0})}_renderDay(e,t){let n=$(this._lang(),e),r=this._draft[e],i=this._submitted||this._touched.has(e)?nr(r):[],a=`d-${e}`;return x`<li class="day" aria-labelledby=${a}>
      <div class="day-head">
        <div class="day-title">
          <h3 id=${a}>${n}</h3>
          <span class="muted small">
            ${r.length?`${r.length} comfort period${r.length>1?`s`:``}`:`Eco all day`}
          </span>
        </div>
        <button
          id=${`add-${e}`}
          class="btn small-btn"
          type="button"
          ?disabled=${t||!ar(r)}
          @click=${()=>this._add(e)}
        >
          ${W(tt)}<span class="btn-text">Add</span><span class="visually-hidden"> period to ${n}</span>
        </button>
        <button
          class="btn small-btn"
          type="button"
          ?disabled=${t}
          @click=${()=>this._openCopyDay(e)}
        >
          ${W(qe)}<span class="btn-text">Copy</span><span class="visually-hidden"> ${n}</span><span class="btn-text">&nbsp;to…</span>
        </button>
      </div>
      ${sr(r)}
      ${r.length?x`<ol class="periods" @change=${()=>this._touch(e)}>
            ${r.map((r,a)=>{let o=i[a]??null,s=`p-${e}-${a}`,c=`${s}-err`,l=`period ${a+1}, ${n}`;return x`<li>
                <div class="field">
                  <label for=${`${s}-start`}>From<span class="visually-hidden"> (${l})</span></label>
                  <input
                    id=${`${s}-start`}
                    type="time"
                    required
                    .value=${r.start}
                    aria-invalid=${o?.field===`start`?`true`:`false`}
                    aria-describedby=${o?.field===`start`?c:w}
                    @input=${t=>this._edit(e,a,`start`,t.target.value)}
                  />
                </div>
                <div class="field">
                  <label for=${`${s}-end`}>To<span class="visually-hidden"> (${l})</span></label>
                  <input
                    id=${`${s}-end`}
                    type="time"
                    required
                    .value=${r.end===`24:00`?`00:00`:r.end}
                    aria-invalid=${o?.field===`end`?`true`:`false`}
                    aria-describedby=${o?.field===`end`?`${c} end-hint`:`end-hint`}
                    @input=${t=>this._edit(e,a,`end`,t.target.value)}
                  />
                </div>
                <button
                  id=${`${s}-remove`}
                  class="icon-btn remove"
                  type="button"
                  aria-label=${`Remove ${l}`}
                  ?disabled=${t}
                  @click=${()=>this._remove(e,a)}
                >
                  ${W(Je)}
                </button>
                ${o?x`<p id=${c} class="error-text">${o.message}</p>`:w}
              </li>`})}
          </ol>`:w}
    </li>`}render(){let e=this.config.rooms,t=x`<button
      class="icon-btn"
      type="button"
      aria-label="Back to overview"
      @click=${()=>F(this,`hub-navigate`,{path:this.basePath||`/`})}
    >
      ${W(Ue)}
    </button>`;if(!e.length)return x`<div class="card">
        <div class="head">${t}<h2>Schedule</h2></div>
        <p>Add a room first; each room has its own week schedule.</p>
      </div>`;let n=this._room,r=!this.isAdmin||this._saving,i=this._lang(),a=e.filter(e=>e.id!==this._selected);return x`<form class="card" aria-labelledby="sched-title" novalidate @submit=${this._submit}>
        <div class="head">
          ${t}
          <h2 id="sched-title">Schedule</h2>
          <label class="visually-hidden" for="room">Room</label>
          <select id="room" class="room-select" .value=${this._selected??``} @change=${this._selectRoom}>
            ${e.map(e=>x`<option value=${e.id??``} ?selected=${e.id===this._selected}>${e.name}</option>`)}
          </select>
        </div>
        ${this.isAdmin?w:x`<p class="banner" role="note">Only administrators can change schedules.</p>`}
        <p class="muted intro">
          Comfort periods per day; outside them the room is at its eco temperature. Up to
          ${6} periods per day.
        </p>
        ${n&&n.mode!==`auto`?x`<div class="banner" role="note">
              <p>${n.name} is not in Auto mode, so it does not follow this schedule yet.</p>
              ${this.isAdmin?x`<button class="btn" type="button" @click=${this._useAuto}>Use schedule</button>`:w}
            </div>`:w}
        <div class="legend" aria-hidden="true">
          <span>Comfort</span><span class="eco">Eco</span>
        </div>
        <p id="end-hint" class="hint">An end time of 00:00 means midnight at the end of the day.</p>
        ${cr()}
        <fieldset class="plain" ?disabled=${r}>
          <legend class="visually-hidden">Week schedule for ${n?.name??``}</legend>
          <ul class="days">
            ${k.map(e=>this._renderDay(e,r))}
          </ul>
        </fieldset>
        <div class="actions">
          <p role="status" class="muted">${this._message}</p>
          ${a.length&&this.isAdmin?x`<button class="btn" type="button" ?disabled=${r} @click=${this._openCopyRooms}>
                ${W(qe)} Copy to rooms…
              </button>`:w}
          ${this._dirty?x`<button class="btn" type="button" ?disabled=${this._saving} @click=${()=>this._load(this._selected)}>
                Discard changes
              </button>`:w}
          <button class="btn primary" type="submit" ?disabled=${r}>
            ${this._saving?`Saving…`:`Save schedule`}
          </button>
        </div>
      </form>

      <dialog id="copy-day" aria-labelledby="cd-title">
        <form method="dialog" @submit=${this._copyDay}>
          <h1 id="cd-title">Copy ${this._copyFrom?$(i,this._copyFrom):``} to…</h1>
          <fieldset>
            <legend>Days</legend>
            ${k.filter(e=>e!==this._copyFrom).map(e=>x`<label class="check"><input type="checkbox" name="day" value=${e} />${$(i,e)}</label>`)}
          </fieldset>
          <div class="actions">
            <button class="btn" value="cancel" formnovalidate>Cancel</button>
            <button class="btn primary" value="copy">Copy</button>
          </div>
        </form>
      </dialog>

      <dialog id="copy-rooms" aria-labelledby="cr-title" aria-describedby="cr-desc">
        <form method="dialog" @submit=${this._copyRooms}>
          <h1 id="cr-title">Copy this schedule to…</h1>
          <p id="cr-desc" class="hint">
            The chosen rooms' schedules are replaced and saved now. Their modes do not change.
          </p>
          <fieldset>
            <legend>Rooms</legend>
            ${a.map(e=>x`<label class="check"><input type="checkbox" name="room" value=${e.id??``} />${e.name}</label>`)}
          </fieldset>
          <div class="actions">
            <button class="btn" value="cancel" formnovalidate>Cancel</button>
            <button class="btn primary" value="copy">Copy and save</button>
          </div>
        </form>
      </dialog>`}static{this.styles=[P,o`
      :host {
        display: block;
        container-type: inline-size;
      }
      form.card {
        display: flex;
        flex-direction: column;
        gap: 12px;
        max-inline-size: 960px;
        padding-block-end: 0;
      }
      .head {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-inline-start: -8px;
        flex-wrap: wrap;
      }
      .head h2 {
        font-size: 1.25rem;
      }
      .room-select {
        inline-size: auto;
        max-inline-size: 16rem;
        margin-inline-start: auto;
      }
      .intro,
      #end-hint,
      .banner p {
        margin: 0;
      }
      .banner {
        align-items: center;
        flex-wrap: wrap;
      }
      .banner p {
        flex: 1;
      }
      .small {
        font-size: 0.875rem;
      }
      fieldset.plain {
        border: none;
        padding: 0;
      }
      .days {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
      }
      .day {
        display: flex;
        flex-direction: column;
        gap: 6px;
        padding-block: 10px;
        border-block-end: 1px solid var(--_divider);
      }
      .day-head {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .day-title {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        column-gap: 12px;
        flex: 1;
        min-inline-size: 6rem;
      }
      .day-head h3 {
        font-size: 1rem;
        min-inline-size: 6.5rem;
      }
      .periods input {
        padding-inline: 0.4em;
      }
      .periods .remove {
        inline-size: 40px;
      }
      /* Narrow: icon-only day buttons; the visually hidden text keeps their names. */
      @container (max-width: 420px) {
        .btn-text {
          position: absolute;
          clip-path: inset(50%);
          overflow: hidden;
          inline-size: 1px;
          block-size: 1px;
          white-space: nowrap;
        }
        .small-btn {
          inline-size: 44px;
          min-block-size: 44px;
          padding: 0;
        }
        .periods li {
          gap: 4px 6px;
        }
      }
      .small-btn {
        min-block-size: 36px;
        padding-inline: 0.75em;
        font-size: 0.875rem;
      }
      .periods {
        list-style: none;
        margin: 4px 0 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      .periods li {
        display: grid;
        grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
        align-items: end;
        gap: 4px 8px;
      }
      .periods .error-text {
        grid-column: 1 / -1;
      }
      @container (min-width: 600px) {
        .periods li {
          grid-template-columns: 10rem 10rem auto;
        }
      }
      .actions {
        display: flex;
        justify-content: flex-end;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
        padding-block: 12px;
        background: var(--_card);
        border-block-start: 1px solid var(--_divider);
      }
      .actions p {
        margin: 0;
        margin-inline-end: auto;
      }
      /* Keep Save in reach on wide layouts; on phones a sticky bar would eat the screen. */
      @container (min-width: 600px) {
        .actions {
          position: sticky;
          inset-block-end: 0;
        }
      }
      dialog fieldset {
        display: flex;
        flex-direction: column;
        margin-block-start: 12px;
      }
    `]}};customElements.get(`adlar-schedule-editor`)||customElements.define(`adlar-schedule-editor`,Dr);var Or=`adlar-heating-panel:entry`,kr=1e3,Ar=3e4,jr=()=>{try{return localStorage.getItem(Or)}catch{return null}},Mr=e=>{try{localStorage.setItem(Or,e)}catch{}},Nr=class extends O{static{this.properties={hass:{attribute:!1},narrow:{type:Boolean},route:{attribute:!1},panel:{attribute:!1},_entries:{state:!0},_entryId:{state:!0},_config:{state:!0},_status:{state:!0},_error:{state:!0},_loadError:{state:!0},_reconnecting:{state:!0},_localPath:{state:!0}}}constructor(){super(),this._unsub=null,this._subscribedEntry=null,this._entriesRequested=!1,this._retryDelay=0,this._refreshOnStatus=!1,this._configSeq=0,this._onReady=()=>{this._retryDelay=0,this._resubscribe()},this._readyConn=null,this.narrow=!1,this._entries=null,this._entryId=null,this._config=null,this._status=null,this._error=``,this._loadError=``,this._localPath=``,this._reconnecting=!1,nn(this)}connectedCallback(){super.connectedCallback(),tn(),this.hass&&this._entryId&&this._subscribe()}disconnectedCallback(){super.disconnectedCallback(),clearTimeout(this._retryTimer),this._retryTimer=void 0,this._unsubscribe(),this._readyConn?.removeEventListener?.(`ready`,this._onReady),this._readyConn=null}willUpdate(e){if(e.has(`hass`)&&this.hass){this._entriesRequested||(this._entriesRequested=!0,this._loadEntries());let e=this.hass.connection;this.isConnected&&e!==this._readyConn&&(this._readyConn?.removeEventListener?.(`ready`,this._onReady),e.addEventListener?.(`ready`,this._onReady),this._readyConn=e)}}async _loadEntries(){try{let e=await ft(this.hass);this._entries=e;let t=jr(),n=e.find(e=>e.entry_id===t)??e[0];n&&await this._selectEntry(n.entry_id)}catch(e){this._loadError=M(e),this._entries=[]}}async _selectEntry(e){this._entryId=e,this._config=null,this._status=null,this._loadError=``,this._configVersion=void 0,this._retryDelay=0,Mr(e),this._resubscribe(),await this._loadConfig(!0)}async _loadConfig(e=!1){let t=this._entryId;if(!t)return;let n=++this._configSeq;try{let e=await pt(this.hass,t);n===this._configSeq&&this._entryId===t&&(this._config=e,this._loadError=``)}catch(r){if(n!==this._configSeq||this._entryId!==t)return;e||!this._config?this._loadError=M(r):this._refreshOnStatus=!0}}_onStatus(e){this._reconnecting&&=!1,this._retryDelay=0;let t=e.config_version,n=t!==void 0&&this._configVersion!==void 0&&t!==this._configVersion;this._configVersion=t,(this._refreshOnStatus||n)&&(this._refreshOnStatus=!1,this._loadConfig()),this._status=e}_subscribe(){let e=this._entryId;if(!e||!this.hass||!this.isConnected||this._unsub&&this._subscribedEntry===e)return;this._unsubscribe(),clearTimeout(this._retryTimer),this._retryTimer=void 0,this._subscribedEntry=e;let t=Ot(this.hass,e,e=>{this._unsub===t&&(e.closed||!e.status?this._lost(t):this._onStatus(e.status))});this._unsub=t,t.catch(()=>{this._unsub===t&&this._lost(t)})}_resubscribe(){this._unsubscribe(),this._refreshOnStatus=this._config!==null,this._subscribe()}_lost(e){if(this._unsub!==e)return;this._unsub=null,this._subscribedEntry=null,e.then(e=>e()).catch(()=>void 0),this._reconnecting=!0,this._refreshOnStatus=!0,this._retryDelay=this._retryDelay?Math.min(this._retryDelay*2,Ar):kr;let t=this._retryDelay*(.8+Math.random()*.4);clearTimeout(this._retryTimer),this._retryTimer=setTimeout(()=>{this._retryTimer=void 0,this._subscribe()},t)}_unsubscribe(){let e=this._unsub;this._unsub=null,this._subscribedEntry=null,e&&e.then(e=>e()).catch(()=>void 0)}_onRoomSaved(e){if(!this._config||!e.id)return;let t=this._config.rooms.some(t=>t.id===e.id)?this._config.rooms.map(t=>t.id===e.id?e:t):[...this._config.rooms,e];this._config={...this._config,rooms:t}}_onRoomDeleted(e){this._config&&={...this._config,rooms:this._config.rooms.filter(t=>t.id!==e)}}get _basePath(){return this.route?.prefix??``}get _path(){return this.route?this.route.path:this._localPath}_view(){let e=this._path.split(`/`).filter(Boolean);if(e[0]===`settings`)return{name:`settings`};if(e[0]===`schedule`)return{name:`schedule`,roomId:e[1]?decodeURIComponent(e[1]):null};if(e[0]===`insights`)return{name:`insights`};if(e[0]===`room`&&e[1]&&e[2]===`insights`)return{name:`room-insights`,roomId:decodeURIComponent(e[1])};if(e[0]===`room`){let t=e[1]?decodeURIComponent(e[1]):`new`;return{name:`room`,roomId:t===`new`?null:t}}return{name:`overview`}}_go(e,t=!1){this.route?Lt(e):this._localPath=e.slice(this._basePath.length),t||this.updateComplete.then(()=>this.renderRoot.querySelector(`main`)?.focus({preventScroll:!1}))}_linkClick(e,t){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this._go(t))}_renderMenuButton(){return this.narrow?I(`ha-menu-button`)?x`<ha-menu-button .hass=${this.hass} .narrow=${this.narrow}></ha-menu-button>`:x`<button
      class="icon-btn"
      type="button"
      aria-label="Open sidebar"
      @click=${()=>F(this,`hass-toggle-menu`)}
    >
      ${W(Ze)}
    </button>`:w}_renderHeader(e){let t=this._basePath,n=[{href:t||`/`,label:`Overview`,current:e.name===`overview`||e.name===`room`},{href:`${t}/schedule`,label:`Schedule`,current:e.name===`schedule`},{href:`${t}/insights`,label:`Insights`,current:e.name===`insights`||e.name===`room-insights`},{href:`${t}/settings`,label:`Settings`,current:e.name===`settings`}],r=this._entries??[];return x`<header class="toolbar">
      ${this._renderMenuButton()}
      <h1 class="title">Heating</h1>
      ${r.length>1?x`<label class="visually-hidden" for="entry">Heat pump</label>
            <select
              id="entry"
              class="entry"
              @change=${e=>this._selectEntry(e.target.value)}
            >
              ${r.map(e=>x`<option value=${e.entry_id} ?selected=${e.entry_id===this._entryId}>
                    ${e.title}
                  </option>`)}
            </select>`:w}
      <nav aria-label="Heating panel">
        ${n.map(e=>x`<a
            href=${e.href}
            aria-current=${e.current?`page`:`false`}
            @click=${t=>this._linkClick(t,e.href)}
            >${e.label}</a
          >`)}
      </nav>
    </header>`}_renderBody(e){if(this._entries===null||this._entryId&&!this._config&&!this._loadError)return x`<p class="center muted" role="status">Loading…</p>`;if(this._loadError)return x`<div class="banner error" role="alert">
        <div>
          <p><strong>The heating hub could not be loaded.</strong></p>
          <p>${this._loadError}</p>
        </div>
      </div>`;if(!this._entryId||!this._config)return x`<div class="card">
        <h2>No heating hub</h2>
        <p class="muted">
          The heating hub is available for Adlar Aurora heat pumps with space heating. Add an Aurora
          with the Adlar Heat Pump integration to get started.
        </p>
      </div>`;let t=this.hass.user?.is_admin??!1;switch(e.name){case`settings`:return x`<adlar-hub-settings
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-hub-settings>`;case`schedule`:return x`<adlar-schedule-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-schedule-editor>`;case`insights`:return x`<adlar-hub-insights
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-hub-insights>`;case`room-insights`:return x`<adlar-room-insights
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-room-insights>`;case`room`:return x`<adlar-room-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-room-editor>`;default:return x`<adlar-hub-overview
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-hub-overview>`}}render(){let e=this._view();return x`
      ${this._renderHeader(e)}
      <main
        tabindex="-1"
        @hub-error=${e=>this._error=e.detail.message}
        @hub-navigate=${e=>this._go(e.detail.path,e.detail.keepFocus)}
        @config-changed=${e=>this._config=e.detail.config}
        @room-saved=${e=>this._onRoomSaved(e.detail.room)}
        @room-deleted=${e=>this._onRoomDeleted(e.detail.roomId)}
      >
        <div class="alert-slot" role="alert">${this._error?x`<div class="banner error">
              <p>${this._error}</p>
              <button
                class="icon-btn dismiss"
                type="button"
                aria-label="Dismiss error"
                @click=${()=>this._error=``}
              >
                ${W(Ke)}
              </button>
            </div>`:w}</div>
        <p class="reconnect muted" role="status">${this._reconnecting?`Live status lost; reconnecting to the heating hub…`:``}</p>
        ${this._renderBody(e)}
      </main>
    `}static{this.styles=[P,o`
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
      .alert-slot:empty,
      .reconnect:empty {
        display: none;
      }
      .reconnect {
        margin: 0;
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
    `]}};customElements.get(`adlar-heating-panel`)||customElements.define(`adlar-heating-panel`,Nr);