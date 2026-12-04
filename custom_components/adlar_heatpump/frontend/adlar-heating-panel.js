var e=globalThis,t=e.ShadowRoot&&(e.ShadyCSS===void 0||e.ShadyCSS.nativeShadow)&&`adoptedStyleSheets`in Document.prototype&&`replace`in CSSStyleSheet.prototype,n=Symbol(),r=new WeakMap,i=class{constructor(e,t,r){if(this._$cssResult$=!0,r!==n)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,n=this.t;if(t&&e===void 0){let t=n!==void 0&&n.length===1;t&&(e=r.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),t&&r.set(n,e))}return e}toString(){return this.cssText}},a=e=>new i(typeof e==`string`?e:e+``,void 0,n),o=(e,...t)=>new i(e.length===1?e[0]:t.reduce((t,n,r)=>t+(e=>{if(!0===e._$cssResult$)return e.cssText;if(typeof e==`number`)return e;throw Error(`Value passed to 'css' function must be a 'css' function result: `+e+`. Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.`)})(n)+e[r+1],e[0]),e,n),s=(n,r)=>{if(t)n.adoptedStyleSheets=r.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let t of r){let r=document.createElement(`style`),i=e.litNonce;i!==void 0&&r.setAttribute(`nonce`,i),r.textContent=t.cssText,n.appendChild(r)}},c=t?e=>e:e=>e instanceof CSSStyleSheet?(e=>{let t=``;for(let n of e.cssRules)t+=n.cssText;return a(t)})(e):e,{is:l,defineProperty:u,getOwnPropertyDescriptor:d,getOwnPropertyNames:ee,getOwnPropertySymbols:te,getPrototypeOf:ne}=Object,f=globalThis,re=f.trustedTypes,ie=re?re.emptyScript:``,ae=f.reactiveElementPolyfillSupport,p=(e,t)=>e,oe={toAttribute(e,t){switch(t){case Boolean:e=e?ie:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},se=(e,t)=>!l(e,t),ce={attribute:!0,type:String,converter:oe,reflect:!1,useDefault:!1,hasChanged:se};Symbol.metadata??=Symbol(`metadata`),f.litPropertyMetadata??=new WeakMap;var m=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=ce){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(e,n,t);r!==void 0&&u(this.prototype,e,r)}}static getPropertyDescriptor(e,t,n){let{get:r,set:i}=d(this.prototype,e)??{get(){return this[t]},set(e){this[t]=e}};return{get:r,set(t){let a=r?.call(this);i?.call(this,t),this.requestUpdate(e,a,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??ce}static _$Ei(){if(this.hasOwnProperty(p(`elementProperties`)))return;let e=ne(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(p(`finalized`)))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(p(`properties`))){let e=this.properties,t=[...ee(e),...te(e)];for(let n of t)this.createProperty(n,e[n])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[e,n]of t)this.elementProperties.set(e,n)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let n=this._$Eu(e,t);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let e of n)t.unshift(c(e))}else e!==void 0&&t.push(c(e));return t}static _$Eu(e,t){let n=t.attribute;return!1===n?void 0:typeof n==`string`?n:typeof e==`string`?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return s(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),r=this.constructor._$Eu(e,n);if(r!==void 0&&!0===n.reflect){let i=(n.converter?.toAttribute===void 0?oe:n.converter).toAttribute(t,n.type);this._$Em=e,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(e,t){let n=this.constructor,r=n._$Eh.get(e);if(r!==void 0&&this._$Em!==r){let e=n.getPropertyOptions(r),i=typeof e.converter==`function`?{fromAttribute:e.converter}:e.converter?.fromAttribute===void 0?oe:e.converter;this._$Em=r;let a=i.fromAttribute(t,e.type);this[r]=a??this._$Ej?.get(r)??a,this._$Em=null}}requestUpdate(e,t,n,r=!1,i){if(e!==void 0){let a=this.constructor;if(!1===r&&(i=this[e]),n??=a.getPropertyOptions(e),!((n.hasChanged??se)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(e)&&!this.hasAttribute(a._$Eu(e,n))))return;this.C(e,t,n)}!1===this.isUpdatePending&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,a??t??this[e]),!0!==i||a!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),!0===r&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[e,t]of this._$Ep)this[e]=t;this._$Ep=void 0}let e=this.constructor.elementProperties;if(e.size>0)for(let[t,n]of e){let{wrapped:e}=n,r=this[t];!0!==e||this._$AL.has(t)||r===void 0||this.C(t,void 0,n,r)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(e=>e.hostUpdate?.()),this.update(t)):this._$EM()}catch(t){throw e=!1,this._$EM(),t}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(e){}firstUpdated(e){}};m.elementStyles=[],m.shadowRootOptions={mode:`open`},m[p(`elementProperties`)]=new Map,m[p(`finalized`)]=new Map,ae?.({ReactiveElement:m}),(f.reactiveElementVersions??=[]).push(`2.1.2`);var le=globalThis,ue=e=>e,h=le.trustedTypes,de=h?h.createPolicy(`lit-html`,{createHTML:e=>e}):void 0,fe=`$lit$`,g=`lit$${Math.random().toFixed(9).slice(2)}$`,pe=`?`+g,me=`<${pe}>`,_=document,v=()=>_.createComment(``),y=e=>e===null||typeof e!=`object`&&typeof e!=`function`,he=Array.isArray,ge=e=>he(e)||typeof e?.[Symbol.iterator]==`function`,_e=`[ 	
\f\r]`,b=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,ve=/-->/g,ye=/>/g,x=RegExp(`>|${_e}(?:([^\\s"'>=/]+)(${_e}*=${_e}*(?:[^ \t\n\f\r"'\`<>=]|("|')|))|$)`,`g`),be=/'/g,xe=/"/g,Se=/^(?:script|style|textarea|title)$/i,Ce=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),S=Ce(1),we=Ce(2),C=Symbol.for(`lit-noChange`),w=Symbol.for(`lit-nothing`),Te=new WeakMap,T=_.createTreeWalker(_,129);function Ee(e,t){if(!he(e)||!e.hasOwnProperty(`raw`))throw Error(`invalid template strings array`);return de===void 0?t:de.createHTML(t)}var De=(e,t)=>{let n=e.length-1,r=[],i,a=t===2?`<svg>`:t===3?`<math>`:``,o=b;for(let t=0;t<n;t++){let n=e[t],s,c,l=-1,u=0;for(;u<n.length&&(o.lastIndex=u,c=o.exec(n),c!==null);)u=o.lastIndex,o===b?c[1]===`!--`?o=ve:c[1]===void 0?c[2]===void 0?c[3]!==void 0&&(o=x):(Se.test(c[2])&&(i=RegExp(`</`+c[2],`g`)),o=x):o=ye:o===x?c[0]===`>`?(o=i??b,l=-1):c[1]===void 0?l=-2:(l=o.lastIndex-c[2].length,s=c[1],o=c[3]===void 0?x:c[3]===`"`?xe:be):o===xe||o===be?o=x:o===ve||o===ye?o=b:(o=x,i=void 0);let d=o===x&&e[t+1].startsWith(`/>`)?` `:``;a+=o===b?n+me:l>=0?(r.push(s),n.slice(0,l)+fe+n.slice(l)+g+d):n+g+(l===-2?t:d)}return[Ee(e,a+(e[n]||`<?>`)+(t===2?`</svg>`:t===3?`</math>`:``)),r]},Oe=class e{constructor({strings:t,_$litType$:n},r){let i;this.parts=[];let a=0,o=0,s=t.length-1,c=this.parts,[l,u]=De(t,n);if(this.el=e.createElement(l,r),T.currentNode=this.el.content,n===2||n===3){let e=this.el.content.firstChild;e.replaceWith(...e.childNodes)}for(;(i=T.nextNode())!==null&&c.length<s;){if(i.nodeType===1){if(i.hasAttributes())for(let e of i.getAttributeNames())if(e.endsWith(fe)){let t=u[o++],n=i.getAttribute(e).split(g),r=/([.?@])?(.*)/.exec(t);c.push({type:1,index:a,name:r[2],strings:n,ctor:r[1]===`.`?je:r[1]===`?`?Me:r[1]===`@`?Ne:D}),i.removeAttribute(e)}else e.startsWith(g)&&(c.push({type:6,index:a}),i.removeAttribute(e));if(Se.test(i.tagName)){let e=i.textContent.split(g),t=e.length-1;if(t>0){i.textContent=h?h.emptyScript:``;for(let n=0;n<t;n++)i.append(e[n],v()),T.nextNode(),c.push({type:2,index:++a});i.append(e[t],v())}}}else if(i.nodeType===8){if(i.data===pe)c.push({type:2,index:a});else{let e=-1;for(;(e=i.data.indexOf(g,e+1))!==-1;)c.push({type:7,index:a}),e+=g.length-1}}a++}}static createElement(e,t){let n=_.createElement(`template`);return n.innerHTML=e,n}};function E(e,t,n=e,r){if(t===C)return t;let i=r===void 0?n._$Cl:n._$Co?.[r],a=y(t)?void 0:t._$litDirective$;return i?.constructor!==a&&(i?._$AO?.(!1),a===void 0?i=void 0:(i=new a(e),i._$AT(e,n,r)),r===void 0?n._$Cl=i:(n._$Co??=[])[r]=i),i!==void 0&&(t=E(e,i._$AS(e,t.values),i,r)),t}var ke=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,r=(e?.creationScope??_).importNode(t,!0);T.currentNode=r;let i=T.nextNode(),a=0,o=0,s=n[0];for(;s!==void 0;){if(a===s.index){let t;s.type===2?t=new Ae(i,i.nextSibling,this,e):s.type===1?t=new s.ctor(i,s.name,s.strings,this,e):s.type===6&&(t=new Pe(i,this,e)),this._$AV.push(t),s=n[++o]}a!==s?.index&&(i=T.nextNode(),a++)}return T.currentNode=_,r}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings===void 0?n._$AI(e[t]):(n._$AI(e,n,t),t+=n.strings.length-2)),t++}},Ae=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,r){this.type=2,this._$AH=w,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=E(this,e,t),y(e)?e===w||e==null||e===``?(this._$AH!==w&&this._$AR(),this._$AH=w):e!==this._$AH&&e!==C&&this._(e):e._$litType$===void 0?e.nodeType===void 0?ge(e)?this.k(e):this._(e):this.T(e):this.$(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==w&&y(this._$AH)?this._$AA.nextSibling.data=e:this.T(_.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,r=typeof n==`number`?this._$AC(e):(n.el===void 0&&(n.el=Oe.createElement(Ee(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let e=new ke(r,this),n=e.u(this.options);e.p(t),this.T(n),this._$AH=e}}_$AC(e){let t=Te.get(e.strings);return t===void 0&&Te.set(e.strings,t=new Oe(e)),t}k(t){he(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let a of t)i===n.length?n.push(r=new e(this.O(v()),this.O(v()),this,this.options)):r=n[i],r._$AI(a),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let t=ue(e).nextSibling;ue(e).remove(),e=t}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},D=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,r,i){this.type=1,this._$AH=w,this._$AN=void 0,this.element=e,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==``||n[1]!==``?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=w}_$AI(e,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)e=E(this,e,t,0),a=!y(e)||e!==this._$AH&&e!==C,a&&(this._$AH=e);else{let r=e,o,s;for(e=i[0],o=0;o<i.length-1;o++)s=E(this,r[n+o],t,o),s===C&&(s=this._$AH[o]),a||=!y(s)||s!==this._$AH[o],s===w?e=w:e!==w&&(e+=(s??``)+i[o+1]),this._$AH[o]=s}a&&!r&&this.j(e)}j(e){e===w?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??``)}},je=class extends D{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===w?void 0:e}},Me=class extends D{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==w)}},Ne=class extends D{constructor(e,t,n,r,i){super(e,t,n,r,i),this.type=5}_$AI(e,t=this){if((e=E(this,e,t,0)??w)===C)return;let n=this._$AH,r=e===w&&n!==w||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,i=e!==w&&(n===w||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH==`function`?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},Pe=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){E(this,e)}},Fe={M:fe,P:g,A:pe,C:1,L:De,R:ke,D:ge,V:E,I:Ae,H:D,N:Me,U:Ne,B:je,F:Pe},Ie=le.litHtmlPolyfillSupport;Ie?.(Oe,Ae),(le.litHtmlVersions??=[]).push(`3.3.3`);var Le=(e,t,n)=>{let r=n?.renderBefore??t,i=r._$litPart$;if(i===void 0){let e=n?.renderBefore??null;r._$litPart$=i=new Ae(t.insertBefore(v(),e),e,void 0,n??{})}return i._$AI(e),i},Re=globalThis,O=class extends m{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Le(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return C}};O._$litElement$=!0,O.finalized=!0,Re.litElementHydrateSupport?.({LitElement:O});var ze=Re.litElementPolyfillSupport;ze?.({LitElement:O}),(Re.litElementVersions??=[]).push(`4.2.2`);var Be=`M16 17V19H2V17S2 13 9 13 16 17 16 17M12.5 7.5A3.5 3.5 0 1 0 9 11A3.5 3.5 0 0 0 12.5 7.5M15.94 13A5.32 5.32 0 0 1 18 17V19H22V17S22 13.37 15.94 13M15 4A3.39 3.39 0 0 0 13.07 4.59A5 5 0 0 1 13.07 10.41A3.39 3.39 0 0 0 15 11A3.5 3.5 0 0 0 15 4Z`,Ve=`M12,4A4,4 0 0,1 16,8C16,9.95 14.6,11.58 12.75,11.93L8.07,7.25C8.42,5.4 10.05,4 12,4M12.28,14L18.28,20L20,21.72L18.73,23L15.73,20H4V18C4,16.16 6.5,14.61 9.87,14.14L2.78,7.05L4.05,5.78L12.28,14M20,18V19.18L15.14,14.32C18,14.93 20,16.35 20,18Z`,He=`M20,11V13H8L13.5,18.5L12.08,19.92L4.16,12L12.08,4.08L13.5,5.5L8,11H20Z`,Ue=`M19,3H18V1H16V3H8V1H6V3H5A2,2 0 0,0 3,5V19A2,2 0 0,0 5,21H10V19H5V8H19V9H21V5A2,2 0 0,0 19,3M21.7,13.35L20.7,14.35L18.65,12.35L19.65,11.35C19.85,11.14 20.19,11.13 20.42,11.35L21.7,12.63C21.89,12.83 21.89,13.15 21.7,13.35M12,18.94L18.07,12.88L20.12,14.88L14.06,21H12V18.94Z`,We=`M19,6.41L17.59,5L12,10.59L6.41,5L5,6.41L10.59,12L5,17.59L6.41,19L12,13.41L17.59,19L19,17.59L13.41,12L19,6.41Z`,Ge=`M19,21H8V7H19M19,5H8A2,2 0 0,0 6,7V21A2,2 0 0,0 8,23H19A2,2 0 0,0 21,21V7A2,2 0 0,0 19,5M16,1H4A2,2 0 0,0 2,3V17H4V3H16V1Z`,Ke=`M19,4H15.5L14.5,3H9.5L8.5,4H5V6H19M6,19A2,2 0 0,0 8,21H16A2,2 0 0,0 18,19V7H6V19Z`,qe=`M17.66 11.2C17.43 10.9 17.15 10.64 16.89 10.38C16.22 9.78 15.46 9.35 14.82 8.72C13.33 7.26 13 4.85 13.95 3C13 3.23 12.17 3.75 11.46 4.32C8.87 6.4 7.85 10.07 9.07 13.22C9.11 13.32 9.15 13.42 9.15 13.55C9.15 13.77 9 13.97 8.8 14.05C8.57 14.15 8.33 14.09 8.14 13.93C8.08 13.88 8.04 13.83 8 13.76C6.87 12.33 6.69 10.28 7.45 8.64C5.78 10 4.87 12.3 5 14.47C5.06 14.97 5.12 15.47 5.29 15.97C5.43 16.57 5.7 17.17 6 17.7C7.08 19.43 8.95 20.67 10.96 20.92C13.1 21.19 15.39 20.8 17.03 19.32C18.86 17.66 19.5 15 18.56 12.72L18.43 12.46C18.22 12 17.66 11.2 17.66 11.2M14.5 17.5C14.22 17.74 13.76 18 13.4 18.1C12.28 18.5 11.16 17.94 10.5 17.28C11.69 17 12.4 16.12 12.61 15.23C12.78 14.43 12.46 13.77 12.33 13C12.21 12.26 12.23 11.63 12.5 10.94C12.69 11.32 12.89 11.7 13.13 12C13.9 13 15.11 13.44 15.37 14.8C15.41 14.94 15.43 15.08 15.43 15.23C15.46 16.05 15.1 16.95 14.5 17.5H14.5Z`,Je=`M3,6H21V8H3V6M3,11H21V13H3V11M3,16H21V18H3V16Z`,Ye=`M19,13H5V11H19V13Z`,Xe=`M20.71,7.04C21.1,6.65 21.1,6 20.71,5.63L18.37,3.29C18,2.9 17.35,2.9 16.96,3.29L15.12,5.12L18.87,8.87M3,17.25V21H6.75L17.81,9.93L14.06,6.18L3,17.25Z`,Ze=`M19,13H13V19H11V13H5V11H11V5H13V11H19V13Z`,Qe=`M13.13 22.19L11.5 18.36C13.07 17.78 14.54 17 15.9 16.09L13.13 22.19M5.64 12.5L1.81 10.87L7.91 8.1C7 9.46 6.22 10.93 5.64 12.5M21.61 2.39C21.61 2.39 16.66 .269 11 5.93C8.81 8.12 7.5 10.53 6.65 12.64C6.37 13.39 6.56 14.21 7.11 14.77L9.24 16.89C9.79 17.45 10.61 17.63 11.36 17.35C13.5 16.53 15.88 15.19 18.07 13C23.73 7.34 21.61 2.39 21.61 2.39M14.54 9.46C13.76 8.68 13.76 7.41 14.54 6.63S16.59 5.85 17.37 6.63C18.14 7.41 18.15 8.68 17.37 9.46C16.59 10.24 15.32 10.24 14.54 9.46M8.88 16.53L7.47 15.12L8.88 16.53M6.24 22L9.88 18.36C9.54 18.27 9.21 18.12 8.91 17.91L4.83 22H6.24M2 22H3.41L8.18 17.24L6.76 15.83L2 20.59V22M2 19.17L6.09 15.09C5.88 14.79 5.73 14.47 5.64 14.12L2 17.76V19.17Z`,$e=`M8 17.85C8 19.04 7.11 20 6 20S4 19.04 4 17.85C4 16.42 6 14 6 14S8 16.42 8 17.85M16.46 12V10.56L18.46 9.43L20.79 10.05L21.31 8.12L19.54 7.65L20 5.88L18.07 5.36L17.45 7.69L15.45 8.82L13 7.38V5.12L14.71 3.41L13.29 2L12 3.29L10.71 2L9.29 3.41L11 5.12V7.38L8.5 8.82L6.5 7.69L5.92 5.36L4 5.88L4.47 7.65L2.7 8.12L3.22 10.05L5.55 9.43L7.55 10.56V12H2V13H22V12H16.46M9.5 12V10.56L12 9.11L14.5 10.56V12H9.5M20 17.85C20 19.04 19.11 20 18 20S16 19.04 16 17.85C16 16.42 18 14 18 14S20 16.42 20 17.85M14 20.85C14 22.04 13.11 23 12 23S10 22.04 10 20.85C10 19.42 12 17 12 17S14 19.42 14 20.85Z`,et=`M21 20V2H3V20H1V23H23V20M19 4V11H17V4M5 4H7V11H5M5 20V13H7V20M9 20V4H15V20M17 20V13H19V20Z`,k=[`mon`,`tue`,`wed`,`thu`,`fri`,`sat`,`sun`],A=`adlar_heatpump/hub`,tt=()=>Object.fromEntries(k.map(e=>[e,[]])),j=e=>({...e,schedule:{...tt(),...e.schedule??{}},use_presence:e.use_presence??!0}),nt={away_temp:16,away_delay_min:15,presence_entities:[],holiday_temp:12,override_default:`next_change`},M=e=>({...e,rooms:e.rooms.map(j),settings:{...nt,...e.settings},holiday:e.holiday??{enabled:!1,until:null}}),rt=async e=>(await e.callWS({type:`${A}/entries`})).entries,it=async(e,t)=>M((await e.callWS({type:`${A}/config/get`,entry_id:t})).config),at=async(e,t,n)=>M((await e.callWS({type:`${A}/settings/save`,entry_id:t,settings:n})).config),ot=async(e,t,n)=>M((await e.callWS({type:`${A}/enabled/set`,entry_id:t,enabled:n})).config),st=async(e,t,n,r)=>M((await e.callWS({type:`${A}/holiday/set`,entry_id:t,enabled:n,until:r})).config),ct=async(e,t,n)=>j((await e.callWS({type:`${A}/room/save`,entry_id:t,room:n})).room),lt=async(e,t,n,r)=>j((await e.callWS({type:`${A}/room/override`,entry_id:t,room_id:n,...r})).room),ut=async(e,t,n)=>j((await e.callWS({type:`${A}/room/override`,entry_id:t,room_id:n,clear:!0})).room),dt=async(e,t,n)=>{await e.callWS({type:`${A}/room/delete`,entry_id:t,room_id:n})},ft=async(e,t,n,r)=>{await e.callWS({type:`${A}/room/boost`,entry_id:t,room_id:n,...r===void 0?{}:{minutes:r}})},pt=async(e,t,n,r)=>{await e.callWS({type:`${A}/room/mode`,entry_id:t,room_id:n,mode:r})},mt=async(e,t,n)=>e.callWS({type:`${A}/area/suggest`,entry_id:t,area_id:n}),ht=(e,t,n)=>e.connection.subscribeMessage(n,{type:`${A}/subscribe`,entry_id:t}),N=e=>{if(e&&typeof e==`object`){let t=e;if(t.message)return t.code?`${t.message} (${t.code})`:t.message}return String(e)},P=e=>e??w,F={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},gt=e=>(...t)=>({_$litDirective$:e,values:t}),_t=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}},{I:vt}=Fe,yt=e=>e.strings===void 0,bt={},xt=(e,t=bt)=>e._$AH=t,I=gt(class extends _t{constructor(e){if(super(e),e.type!==F.PROPERTY&&e.type!==F.ATTRIBUTE&&e.type!==F.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!yt(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[t]){if(t===C||t===w)return t;let n=e.element,r=e.name;if(e.type===F.PROPERTY){if(t===n[r])return C}else if(e.type===F.BOOLEAN_ATTRIBUTE){if(!!t===n.hasAttribute(r))return C}else if(e.type===F.ATTRIBUTE&&n.getAttribute(r)===t+``)return C;return xt(e),t}}),L=o`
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
`,R=(e,t,n={},r={})=>{e.dispatchEvent(new CustomEvent(t,{detail:n,bubbles:r.bubbles??!0,composed:r.composed??!0}))},St=(e,t=!1)=>{t?history.replaceState(history.state,``,e):history.pushState(null,``,e),R(window,`location-changed`,{replace:t})},z=e=>customElements.get(e)!==void 0,B=e=>{if(e==null||e===``)return null;if(typeof e==`number`)return new Date(e<0xe8d4a51000?e*1e3:e);let t=new Date(e);return Number.isNaN(t.getTime())?null:t},V=e=>e.locale?.language??e.language??navigator.language,H=(e,t,n=1,r=``)=>{if(t==null||!Number.isFinite(t))return`—`;let i=new Intl.NumberFormat(V(e),{minimumFractionDigits:n,maximumFractionDigits:n}).format(t);return r?`${i}${r===`%`?``:`\xA0`}${r}`:i},Ct=e=>e.config.unit_system?.temperature??`°C`,U=(e,t)=>H(e,t,1,Ct(e)),wt=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=H(e,Math.abs(t),1,Ct(e));return t>0?`+${n}`:t<0?`−${n}`:n},Tt=(e,t)=>{if(t==null||!Number.isFinite(t))return`—`;let n=e.config.currency;try{if(n)return new Intl.NumberFormat(V(e),{style:`currency`,currency:n}).format(t)}catch{}return H(e,t,2)},Et=(e,t)=>t?new Intl.DateTimeFormat(V(e),{timeStyle:`short`}).format(t):`—`,Dt=(e,t)=>e.getFullYear()===t.getFullYear()&&e.getMonth()===t.getMonth()&&e.getDate()===t.getDate(),W=(e,t,n=new Date)=>{if(!t)return`—`;if(Dt(t,n))return Et(e,t);let r=Math.abs(t.getTime()-n.getTime())<5184e5?{weekday:`short`,hour:`2-digit`,minute:`2-digit`}:{dateStyle:`medium`,timeStyle:`short`};return new Intl.DateTimeFormat(V(e),r).format(t)},G=e=>String(e).padStart(2,`0`),Ot=e=>e?`${e.getFullYear()}-${G(e.getMonth()+1)}-${G(e.getDate())}T${G(e.getHours())}:${G(e.getMinutes())}`:``,kt=e=>{if(!e)return null;let t=new Date(e);return Number.isNaN(t.getTime())?null:t.toISOString()},K=(e,t)=>e.states[t]?.attributes.friendly_name??t,q=(e,t)=>t&&e.areas?.[t]?.name||t||``,At=(e,t)=>{let n=e.entities?.[t];return n?n.area_id?n.area_id:n.device_id&&e.devices?.[n.device_id]?.area_id||null:null},jt={trv_unavailable:`A radiator valve is unavailable`,sensor_stale:`A temperature sensor has not reported recently`,sensor_unavailable:`A temperature sensor is unavailable`,conflict:`A radiator valve is also controlled by another integration (RoomMind / Better Thermostat)`,no_valve:`No valve position is known for a radiator valve; demand uses the room deficit only`,heat_pump_unavailable:`The heat pump is unavailable`,dhw_only:`The heat pump is in a hot-water-only mode; space heating is not possible`,no_rooms:`No rooms configured yet`,no_temperature:`No temperature is known for this room (sensor and radiator valves unavailable)`,adaptive_control_off:`Adaptive control is off or does not apply its setpoint; the flow adjustment is shown but not applied`,heat_pump_cooling:`The heat pump is cooling; the hub does not switch it`,heat_pump_off:`A room calls for heat but the heat pump was switched off outside the hub; switch it on to heat`},Mt=(e,t,n)=>{let r=jt[t.key]??t.key.replaceAll(`_`,` `),i=[];return n&&i.push(n),t.entity_id&&i.push(K(e,t.entity_id)),i.length?`${r}: ${i.join(` · `)}`:r},Nt={valve_open:`A valve is fully open and its room is still below target`,valves_throttled:`All calling valves are throttling`,no_demand:`No room is calling for heat`,hold:`Holding`,min_run:`Waiting for minimum run time`,min_off:`Waiting for minimum off time`,deficit:`Following the weighted room deficit`,disabled:`Hub disabled`,off:`Flow control off`},Pt=e=>e?Nt[e]??e.replaceAll(`_`,` `):`—`,J=(e,t)=>S`<svg
    class="icon"
    viewBox="0 0 24 24"
    aria-hidden=${t?`false`:`true`}
    role=${P(t?`img`:void 0)}
    aria-label=${P(t)}
    focusable="false"
  >
    ${we`<path d=${e}></path>`}
  </svg>`,Ft=0,It=e=>`${e}-${++Ft}`,Lt=[`ha-selector`,`ha-switch`],Rt=!1,zt=async()=>{if(!(Rt||z(`ha-selector`))){Rt=!0;try{await Promise.race([customElements.whenDefined(`partial-panel-resolver`),new Promise((e,t)=>setTimeout(()=>t(Error(`timeout`)),5e3))]);let e=document.createElement(`partial-panel-resolver`);e.hass={panels:[{url_path:`tmp`,component_name:`config`}]},e._updateRoutes?.(),await e.routerOptions?.routes?.tmp?.load?.(),await customElements.whenDefined(`ha-panel-config`),await document.createElement(`ha-panel-config`).routerOptions?.routes?.automation?.load?.()}catch{}}},Y=e=>{for(let t of Lt)z(t)||customElements.whenDefined(t).then(()=>e.requestUpdate())},Bt=e=>z(`ha-switch`)?S`<ha-switch
        id=${e.id}
        .checked=${I(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      ></ha-switch>`:S`<input
        id=${e.id}
        class="switch"
        type="checkbox"
        role="switch"
        .checked=${I(e.checked)}
        ?disabled=${e.disabled??!1}
        aria-labelledby=${e.labelledby}
        @change=${t=>e.onChange(t.target.checked)}
      />`,Vt=class extends O{static{this.properties={hass:{attribute:!1},kind:{},label:{},helper:{},value:{attribute:!1},multiple:{type:Boolean},disabled:{type:Boolean},filters:{attribute:!1},exclude:{attribute:!1},areaId:{attribute:!1},_query:{state:!0}}}constructor(){super(),this._id=It(`picker`),this.kind=`entity`,this.label=``,this.helper=``,this.value=null,this.multiple=!1,this.disabled=!1,this.filters=[],this.exclude=[],this.areaId=null,this._query=``}connectedCallback(){super.connectedCallback(),z(`ha-selector`)||customElements.whenDefined(`ha-selector`).then(()=>this.requestUpdate())}_emit(e){this.value=e,R(this,`value-changed`,{value:e},{composed:!1})}render(){return z(`ha-selector`)?this._renderHa():this._renderNative()}_selector(){if(this.kind===`area`)return{area:{}};let e=this.filters.flatMap(e=>e.device_class?.length?e.device_class.map(t=>({domain:e.domain,device_class:t})):[{domain:e.domain}]);return{entity:{multiple:this.multiple,filter:e,...this.exclude.length?{exclude_entities:this.exclude}:{}}}}_renderHa(){let e=this.multiple?Array.isArray(this.value)?this.value:[]:this.value;return S`<ha-selector
      .hass=${this.hass}
      .selector=${this._selector()}
      .value=${e??void 0}
      .label=${this.label}
      .helper=${this.helper||void 0}
      .disabled=${this.disabled}
      .required=${!1}
      @value-changed=${e=>{e.stopPropagation();let t=e.detail.value;this.multiple?this._emit(Array.isArray(t)?t:[]):this._emit(typeof t==`string`&&t?t:null)}}
    ></ha-selector>`}_matches(e){let[t]=e.entity_id.split(`.`);return this.exclude.includes(e.entity_id)||this.hass.entities?.[e.entity_id]?.hidden?!1:this.filters.some(n=>n.domain===t&&(!n.device_class?.length||n.device_class.includes(e.attributes.device_class??``))&&(!n.unit||e.attributes.unit_of_measurement===n.unit))}_options(){if(this.kind===`area`)return Object.values(this.hass.areas??{}).map(e=>({value:e.area_id,label:e.name,inArea:!1})).sort((e,t)=>e.label.localeCompare(t.label));let e=new Set(Array.isArray(this.value)?this.value:this.value?[this.value]:[]),t=Object.values(this.hass.states).filter(t=>this._matches(t)||e.has(t.entity_id)).map(e=>({value:e.entity_id,label:K(this.hass,e.entity_id),inArea:!!this.areaId&&At(this.hass,e.entity_id)===this.areaId}));for(let n of e)this.hass.states[n]||t.push({value:n,label:n,inArea:!1});return t.sort((e,t)=>Number(t.inArea)-Number(e.inArea)||e.label.localeCompare(t.label))}_renderNative(){let e=`${this._id}-help`,t=this._options(),n=this.helper?S`<span id=${e} class="hint">${this.helper}</span>`:w;if(!this.multiple){let r=typeof this.value==`string`?this.value:``;return S`<div class="field">
        <label for=${this._id}>${this.label}</label>
        <select
          id=${this._id}
          ?disabled=${this.disabled}
          aria-describedby=${P(this.helper?e:void 0)}
          @change=${e=>{let t=e.target.value;this._emit(t||null)}}
        >
          <option value="" ?selected=${r===``}>— None —</option>
          ${t.map(e=>S`<option value=${e.value} ?selected=${e.value===r}>
                ${e.label}${e.inArea?` (${q(this.hass,this.areaId)})`:``}
              </option>`)}
        </select>
        ${n}
      </div>`}let r=new Set(Array.isArray(this.value)?this.value:[]),i=this._query.trim().toLowerCase(),a=t.filter(e=>r.has(e.value)||!i||e.label.toLowerCase().includes(i)||e.value.toLowerCase().includes(i));return a.sort((e,t)=>Number(r.has(t.value))-Number(r.has(e.value))),S`<fieldset
      class="multi"
      ?disabled=${this.disabled}
      aria-describedby=${P(this.helper?e:void 0)}
    >
      <legend>${this.label}</legend>
      ${n}
      ${t.length>8?S`<label class="visually-hidden" for=${`${this._id}-q`}>Filter ${this.label}</label>
            <input
              id=${`${this._id}-q`}
              type="search"
              placeholder="Filter…"
              autocomplete="off"
              spellcheck="false"
              .value=${this._query}
              @input=${e=>this._query=e.target.value}
            />`:w}
      ${a.length===0?S`<p class="hint">No matching entities.</p>`:S`<ul class="options">
            ${a.map((e,n)=>{let i=`${this._id}-${n}`;return S`<li>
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
    </fieldset>`}static{this.styles=[L,o`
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
    `]}};customElements.get(`adlar-picker`)||customElements.define(`adlar-picker`,Vt);var Ht={comfort:`Comfort`,eco:`Eco`,off:`Off`,boost:`Boost`,window:`Window open`,away:`Away`,holiday:`Holiday`,override:`Override`},Ut=[{mode:`auto`,label:`Auto`},{mode:`comfort`,label:`Comfort`},{mode:`eco`,label:`Eco`},{mode:`off`,label:`Off`}],Wt=5,Gt=30,Kt=.5,qt=800,Jt=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_pending:{state:!0},_busy:{state:!0},_holidayUntil:{state:!0}}}constructor(){super(),this._timers=new Map,this._inflight=new Set,this.status=null,this.isAdmin=!1,this.basePath=``,this._pending={},this._busy={},this._holidayUntil=``,Y(this)}disconnectedCallback(){super.disconnectedCallback();for(let[e,t]of this._timers)clearTimeout(t),this._commitTarget(e);this._timers.clear()}willUpdate(e){if(e.has(`status`)){let e=Object.keys(this._pending).filter(e=>!this._timers.has(e)&&!this._inflight.has(e));e.length&&this._dropPending(e)}}_dropPending(e){let t={...this._pending};for(let n of e)delete t[n];this._pending=t}_error(e){R(this,`hub-error`,{message:N(e)})}async _run(e,t){this._busy={...this._busy,[e]:!0};try{await t()}catch(e){this._error(e)}finally{let{[e]:t,...n}=this._busy;this._busy=n}}_heatPumpState(){let e=this.status?.heat_pump;return e?e.available===!1?`Unavailable`:e.power===!1?`Off`:e.defrost?`Defrosting`:e.compressor_running?`Heating`:e.power?`Idle`:`Unknown`:`Unknown`}_renderHouse(){let e=this.status,t=e?.heat_pump??null,n=e?.flow??null,r=this.config.rooms.find(t=>t.id===e?.demand_room_id)?.name,i=B(n?.next_step_at),a=this._heatPumpState(),o=e?.demand_pct??null;return S`<section class="card house" aria-labelledby="house-title">
      <div class="house-head">
        <div>
          <h2 id="house-title">House</h2>
          <p class="muted hp-state">
            ${t?.defrost?J($e):t?.compressor_running?J(qe):w}
            Heat pump: <strong>${a}</strong>${t?.mode?S` · ${t.mode}`:w}
          </p>
        </div>
        <div class="master">
          <span id="master-label">Heating hub</span>
          ${Bt({id:`master`,checked:this.config.enabled,disabled:!this.isAdmin||this._busy.master,labelledby:`master-label`,onChange:e=>this._run(`master`,async()=>{let t=await ot(this.hass,this.entryId,e);R(this,`config-changed`,{config:t})})})}
        </div>
      </div>

      <dl class="stats">
        <div><dt>Flow</dt><dd>${U(this.hass,t?.flow_temp)}</dd></div>
        <div><dt>Return</dt><dd>${U(this.hass,t?.return_temp)}</dd></div>
        <div><dt>Outdoor</dt><dd>${U(this.hass,t?.outdoor_temp)}</dd></div>
        <div>
          <dt>Setpoint</dt>
          <dd>
            ${U(this.hass,t?.setpoint)}
            ${n?.adjustment_c?S`<span class="muted small">(${wt(this.hass,n.adjustment_c)})</span>`:w}
          </dd>
        </div>
        <div><dt>COP</dt><dd>${H(this.hass,t?.cop,2)}</dd></div>
        <div><dt>Power</dt><dd>${H(this.hass,t?.power_w,0,`W`)}</dd></div>
        <div><dt>Cost today</dt><dd>${Tt(this.hass,t?.daily_cost)}</dd></div>
        <div>
          <dt>Demand</dt>
          <dd>${H(this.hass,o,0,`%`)}${r?S` <span class="muted small">· ${r}</span>`:w}</dd>
        </div>
      </dl>
      ${this._renderBar(o,`House heat demand`)}
      <p class="flow muted">
        Flow control: ${Pt(n?.reason)}${i?S` · next step ${Et(this.hass,i)}`:w}
      </p>
      ${this._renderAway()}
    </section>`}_renderPresence(){let e=this.status?.presence;if(!e?.configured)return w;let t=B(e.away_since);return S`<span class="chip presence ${e.home?`home`:`away`}">
      ${J(e.home?Be:Ve)}
      ${e.home?`Someone home`:S`Away${t?S` since ${W(this.hass,t)}`:w}`}
    </span>`}_holiday(){let e=this.status?.holiday??this.config.holiday,t=B(e?.until??null);return{enabled:e?.enabled??!1,until:t?t.toISOString():null}}_applyHoliday(e,t){return this._run(`holiday`,async()=>{let n=await st(this.hass,this.entryId,e,t);R(this,`config-changed`,{config:n})})}_holidayUntilChanged(e){let t=kt(e.value),n=t!==null&&Date.parse(t)<=Date.now();e.setCustomValidity(n?`Choose a time in the future.`:``),e.setAttribute(`aria-invalid`,n?`true`:`false`),n?e.reportValidity():(this._holidayUntil=e.value,this._holiday().enabled&&this._applyHoliday(!0,t))}_renderAway(){let e=this._holiday(),t=e.enabled?Ot(B(e.until)):this._holidayUntil,n=!this.isAdmin||!!this._busy.holiday;return S`<div class="away">
      <div class="holiday">
        <div class="master">
          <span id="holiday-label">Holiday mode</span>
          ${Bt({id:`holiday`,checked:e.enabled,disabled:n,labelledby:`holiday-label`,onChange:e=>void this._applyHoliday(e,e?kt(this._holidayUntil):null)})}
        </div>
        <div class="field until">
          <label for="holiday-until">Until <span class="muted">(optional)</span></label>
          <input
            id="holiday-until"
            type="datetime-local"
            .value=${I(t)}
            min=${Ot(new Date)}
            ?disabled=${n}
            aria-invalid="false"
            aria-describedby="holiday-help"
            @change=${e=>this._holidayUntilChanged(e.target)}
          />
        </div>
        <p id="holiday-help" class="hint">
          ${e.enabled?e.until?`All rooms are at the holiday temperature until ${W(this.hass,B(e.until))}.`:`All rooms are at the holiday temperature until you switch it off.`:`Keeps all rooms at the holiday (frost protection) temperature. Leave the end empty to switch it off yourself.`}
        </p>
      </div>
      ${this._renderPresence()}
    </div>`}_renderBar(e,t){let n=e===null||!Number.isFinite(e)?null:Math.max(0,Math.min(100,e));return S`<div
      class="bar"
      role="meter"
      aria-label=${t}
      aria-valuemin="0"
      aria-valuemax="100"
      aria-valuenow=${P(n??void 0)}
      aria-valuetext=${n===null?`Unknown`:`${Math.round(n)}%`}
    >
      <div class="bar-fill" style="inline-size: ${n??0}%"></div>
    </div>`}_baseTarget(e,t){return t?.override?.target??t?.target??(e.mode===`eco`||t?.scheduled_mode===`eco`?e.eco_temp:e.comfort_temp)}_canAdjust(e,t){return this.isAdmin&&e.mode!==`off`&&![`off`,`window`,`holiday`].includes(t)}_nudge(e,t,n){if(!e.id)return;let r=e.id,i=this._pending[r]??this._baseTarget(e,t),a=Math.min(Gt,Math.max(Wt,Math.round((i+n)/Kt)*Kt));this._pending={...this._pending,[r]:a},clearTimeout(this._timers.get(r)),this._timers.set(r,setTimeout(()=>{this._timers.delete(r),this._commitTarget(r)},qt))}async _commitTarget(e){let t=this._pending[e];if(t!==void 0){this._inflight.add(e);try{await lt(this.hass,this.entryId,e,{target:t,duration:this.config.settings.override_default})}catch(t){this._error(t),this._dropPending([e])}finally{this._inflight.delete(e)}}}_renderRoom(e,t){let n=e.id??``,r=`room-${n}`,i=t?.effective_mode??(e.mode===`auto`?`eco`:e.mode),a=this._pending[n],o=a??t?.target??null,s=i===`boost`,c=B(t?.boost_until),l=this._canAdjust(e,i),u=t?.name??e.name,d=`${this.basePath}/room/${encodeURIComponent(n)}`;return S`<li class="card room" aria-labelledby=${r}>
      <div class="room-head">
        <h3 id=${r}>${u}</h3>
        <span class="chip mode-${i}">${Ht[i]??i}</span>
        <span class="flags">
          ${t?.calling?S`<span class="calling">${J(qe,`Calling for heat`)}</span>`:w}
          ${t?.window_open?S`<span class="window">${J(et,`Window open`)}</span>`:w}
        </span>
        ${this.isAdmin?S`<a
              class="icon-btn edit"
              href=${d}
              aria-label=${`Edit ${u}`}
              @click=${e=>this._navigateClick(e,d)}
              >${J(Xe)}</a
            >`:w}
      </div>

      <div class="temps">
        <div class="current">
          <span class="visually-hidden">Current temperature</span>
          <span class="big">${U(this.hass,t?.temperature)}</span>
        </div>
        <div class="target" role="group" aria-label=${`Target temperature for ${u}`}>
          <button
            class="icon-btn"
            type="button"
            aria-label="Lower target"
            ?disabled=${!l||(o??Wt)<=Wt}
            @click=${()=>this._nudge(e,t,-.5)}
          >
            ${J(Ye)}
          </button>
          <output aria-live="polite" class=${a===void 0?``:`pending`}>
            <span class="visually-hidden">Target</span>
            ${a===void 0&&(i===`off`||i===`window`)?`Off`:U(this.hass,o)}
          </output>
          <button
            class="icon-btn"
            type="button"
            aria-label="Raise target"
            ?disabled=${!l||(o??Gt)>=Gt}
            @click=${()=>this._nudge(e,t,Kt)}
          >
            ${J(Ze)}
          </button>
        </div>
      </div>

      ${this._renderSchedule(e,t,u)}
      ${this._renderBar(t?.valve_pct??null,`Valve opening in ${u}`)}
      <p class="muted small valve-text">
        Valve ${H(this.hass,t?.valve_pct,0,`%`)}
        ${t?.deficit?S` · ${H(this.hass,t.deficit,1,`K`)} below target`:w}
      </p>

      <div class="room-actions">
        <fieldset class="modes" ?disabled=${!this.isAdmin||this._busy[`mode-${n}`]}>
          <legend class="visually-hidden">Mode for ${u}</legend>
          ${Ut.map(({mode:t,label:r})=>S`<label class="seg">
              <input
                type="radio"
                name=${`mode-${n}`}
                value=${t}
                .checked=${I(e.mode===t)}
                @change=${()=>this._run(`mode-${n}`,async()=>{await pt(this.hass,this.entryId,n,t),R(this,`room-saved`,{room:{...e,mode:t}})})}
              />
              <span>${r}</span>
            </label>`)}
        </fieldset>
        <button
          class="btn boost"
          type="button"
          aria-pressed=${s?`true`:`false`}
          ?disabled=${!this.isAdmin||this._busy[`boost-${n}`]||e.mode===`off`}
          @click=${()=>this._run(`boost-${n}`,()=>ft(this.hass,this.entryId,n,s?0:void 0))}
        >
          ${J(Qe)}
          ${s?S`Boost${c?S` until ${Et(this.hass,c)}`:w}`:`Boost`}
        </button>
      </div>
    </li>`}_renderSchedule(e,t,n){let r=e.id??``,i=t?.override??null,a=t?.next_change??null;if(!i&&!a)return w;let o=B(i?.until),s=i?.target!==null&&i?.target!==void 0?U(this.hass,i.target):i?.mode?Ht[i.mode]??i.mode:``;return S`<div class="sched-lines small">
      ${i?S`<p class="override">
            <span
              >Override${s?S` ${s}`:w}
              ${o?S`until ${W(this.hass,o)}`:`until cleared`}</span
            >
            ${this.isAdmin?S`<button
                  class="icon-btn clear"
                  type="button"
                  aria-label=${`Clear override in ${n}`}
                  ?disabled=${this._busy[`ov-${r}`]}
                  @click=${()=>this._run(`ov-${r}`,async()=>{this._dropPending([r]),await ut(this.hass,this.entryId,r)})}
                >
                  ${J(We)}
                </button>`:w}
          </p>`:w}
      ${a?S`<p class="muted">
            ${t?.scheduled_mode?S`Schedule: ${Ht[t.scheduled_mode]} · `:w}Next:
            ${Ht[a.mode]??a.mode} at ${W(this.hass,B(a.at))}
          </p>`:w}
    </div>`}_navigateClick(e,t){e.defaultPrevented||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),R(this,`hub-navigate`,{path:t}))}_renderWarnings(){let e=this.status?.warnings??[];if(!e.length)return w;let t=e=>this.config.rooms.find(t=>t.id===e)?.name;return S`<section class="banner" aria-labelledby="warn-title">
      <div>
        <h2 id="warn-title" class="banner-title">
          ${e.length===1?`1 warning`:`${e.length} warnings`}
        </h2>
        <ul>
          ${e.map(e=>S`<li>${Mt(this.hass,e,t(e.room_id))}</li>`)}
        </ul>
      </div>
    </section>`}render(){let e=new Map((this.status?.rooms??[]).map(e=>[e.id,e])),t=`${this.basePath}/room/new`;return S`
      ${this._renderWarnings()}
      ${this.config.enabled?w:S`<p class="banner" role="note">
            The heating hub is off: rooms and the heat pump are not being controlled.
          </p>`}
      ${this._renderHouse()}
      <div class="rooms-head">
        <h2 id="rooms-title">Rooms</h2>
        ${this.isAdmin?S`<a
              class="btn primary"
              href=${t}
              @click=${e=>this._navigateClick(e,t)}
              >${J(Ze)} Add room</a
            >`:w}
      </div>
      ${this.config.rooms.length?S`<ul class="rooms" aria-labelledby="rooms-title">
            ${this.config.rooms.map(t=>this._renderRoom(t,e.get(t.id??``)))}
          </ul>`:S`<div class="card empty">
            <p>No rooms yet.</p>
            <p class="muted">
              Add a room, pick its Home Assistant area and the radiator valves (TRVs) in it. The hub
              then controls those valves and steers the heat pump's flow temperature from the
              rooms' real demand.
            </p>
          </div>`}
    `}static{this.styles=[L,o`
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
      .chip.mode-window,
      .chip.mode-override {
        background: color-mix(in srgb, var(--_accent) 18%, transparent);
      }
      .chip.mode-away,
      .chip.mode-holiday,
      .chip.presence.away {
        background: color-mix(in srgb, var(--_warn) 22%, transparent);
      }
      .chip.presence {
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
    `]}};customElements.get(`adlar-hub-overview`)||customElements.define(`adlar-hub-overview`,Jt);var X=1440,Z=e=>{let t=/^(\d{2}):(\d{2})$/.exec(e);if(!t)return NaN;let n=Number(t[1]),r=Number(t[2]);return n>24||r>59||n===24&&r!==0?NaN:n*60+r},Yt=e=>{let t=Math.max(0,Math.min(X,Math.round(e)));return`${String(Math.floor(t/60)).padStart(2,`0`)}:${String(t%60).padStart(2,`0`)}`},Q=()=>Object.fromEntries(k.map(e=>[e,[]])),Xt=e=>Object.fromEntries(k.map(t=>[t,(e[t]??[]).map(e=>({...e}))])),$=(e,t,n=`long`)=>new Intl.DateTimeFormat(e,{weekday:n,timeZone:`UTC`}).format(new Date(Date.UTC(2024,0,1+k.indexOf(t)))),Zt=e=>{let t=e.map(e=>{let t=Z(e.start),n=Z(e.end);return Number.isNaN(t)||t>=X?{field:`start`,message:`Enter a start time.`}:Number.isNaN(n)?{field:`end`,message:`Enter an end time.`}:n<=t?{field:`end`,message:`The end must be after the start.`}:null}),n=e.map((e,t)=>({i:t,s:Z(e.start),e:Z(e.end)})).filter(e=>t[e.i]===null).sort((e,t)=>e.s-t.s);for(let r=1;r<n.length;r++){let i=n[r-1],a=n[r];a.s<i.e&&(t[a.i]={field:`start`,message:`Overlaps the period ${e[i.i].start}–${e[i.i].end}.`})}return e.length>6&&(t[6]??={field:`start`,message:`At most 6 periods per day.`}),t},Qt=e=>k.every(t=>Zt(e[t]).every(e=>e===null)),$t=e=>Object.fromEntries(k.map(t=>[t,[...e[t]].sort((e,t)=>Z(e.start)-Z(t.start)).map(e=>({...e}))])),en=e=>{if(e.length>=6)return null;let t=e.map(e=>Z(e.end)).filter(e=>!Number.isNaN(e)),n=t.length?Math.max(...t):360;return n>=X?null:{start:Yt(n),end:Yt(Math.min(X,n+120))}},tn=e=>k.every(t=>!e[t]?.length),nn=e=>S`<div class="day-bar" aria-hidden="true">
    ${e.map(e=>{let t=Z(e.start),n=Z(e.end);return Number.isNaN(t)||Number.isNaN(n)||n<=t?w:S`<span
        class="period"
        style="inset-inline-start:${t/X*100}%;inline-size:${(n-t)/X*100}%"
      ></span>`})}
  </div>`,rn=()=>S`<div class="hour-scale" aria-hidden="true">
    ${[0,6,12,18,24].map(e=>S`<span style="inset-inline-start:${e/24*100}%">${String(e).padStart(2,`0`)}</span>`)}
  </div>`,an=[{value:`auto`,label:`Auto`,help:`Follow the week schedule: comfort inside its periods, eco outside.`},{value:`comfort`,label:`Comfort`,help:`Always the comfort temperature.`},{value:`eco`,label:`Eco`,help:`Always the eco temperature.`},{value:`off`,label:`Off`,help:`No heating in this room (valves closed).`}],on=(e,t)=>JSON.stringify(e)===JSON.stringify(t),sn=[{domain:`climate`}],cn=[{domain:`sensor`,device_class:[`temperature`]}],ln=[{domain:`binary_sensor`,device_class:[`window`,`door`,`opening`]}],un=[{domain:`number`,unit:`%`},{domain:`sensor`,unit:`%`}],dn=()=>({name:``,area_id:null,trvs:[],temperature_sensor:null,valve_entities:{},window_sensors:[],comfort_temp:21,eco_temp:18,mode:`comfort`,weight:1,trv_compensation:!0,schedule:Q(),use_presence:!0}),fn=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},status:{attribute:!1},roomId:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_room:{state:!0},_saving:{state:!0},_message:{state:!0},_notFound:{state:!0}}}constructor(){super(),this._loadedFor=void 0,this._base=null,this._suggestSeq=0,this.status=null,this.roomId=null,this.isAdmin=!1,this.basePath=``,this._room=dn(),this._saving=!1,this._message=``,this._notFound=!1,Y(this)}willUpdate(e){if((e.has(`roomId`)||e.has(`config`))&&this._loadedFor!==this.roomId){if(this.roomId===null)this._room=dn(),this._notFound=!1,this._loadedFor=null;else if(this.config){let e=this.config.rooms.find(e=>e.id===this.roomId);this._notFound=!e,e&&(this._room=structuredClone(e)),this._base=e??null,this._loadedFor=this.roomId}this._message=``}else if(e.has(`config`)&&this.roomId!==null&&this.config){let e=this.config.rooms.find(e=>e.id===this.roomId);e?this._base&&!on(e,this._base)&&on(this._room,this._base)&&(this._room=structuredClone(e),this._base=e):this._notFound=!0}}get _dirty(){return this._base!==null&&!on(this._room,this._base)}get _isNew(){return this.roomId===null}_patch(e){this._room={...this._room,...e}}_ownClimates(){return Object.values(this.hass.entities??{}).filter(e=>e.platform===`adlar_heatpump`&&e.entity_id.startsWith(`climate.`)).map(e=>e.entity_id)}async _areaChanged(e){if(this._patch({area_id:e}),!e)return;let t=++this._suggestSeq;try{let n=await mt(this.hass,this.entryId,e);if(t!==this._suggestSeq)return;let r=this._room,i={},a=[];r.name.trim()||(i.name=q(this.hass,e)),!r.trvs.length&&n.trvs.length&&(i.trvs=n.trvs,a.push(`${n.trvs.length} radiator valve${n.trvs.length>1?`s`:``}`)),!r.temperature_sensor&&n.temperature_sensors.length&&(i.temperature_sensor=n.temperature_sensors[0]??null,a.push(`a temperature sensor`)),!r.window_sensors.length&&n.window_sensors.length&&(i.window_sensors=n.window_sensors,a.push(`${n.window_sensors.length} window sensor${n.window_sensors.length>1?`s`:``}`)),!Object.keys(r.valve_entities).length&&Object.keys(n.valve_entities).length&&(i.valve_entities=n.valve_entities,a.push(`valve position entities`)),this._patch(i),this._message=a.length?`Filled in ${a.join(`, `)} from ${q(this.hass,e)}. Check them before saving.`:`No new devices found in ${q(this.hass,e)}.`}catch(e){R(this,`hub-error`,{message:N(e)})}}_setTrvs(e){let t=Object.fromEntries(Object.entries(this._room.valve_entities).filter(([t])=>e.includes(t)));this._patch({trvs:e,valve_entities:t})}_setValve(e,t){let n={...this._room.valve_entities};t?n[e]=t:delete n[e],this._patch({valve_entities:n})}_back(){R(this,`hub-navigate`,{path:this.basePath||`/`})}async _submit(e){e.preventDefault();let t=e.target;if(t.querySelector(`#eco`)?.setCustomValidity(this._room.eco_temp>this._room.comfort_temp?`Eco temperature should not be higher than the comfort temperature.`:``),!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e={...this._room,name:this._room.name.trim()};this._isNew&&delete e.id;let t=await ct(this.hass,this.entryId,e);R(this,`room-saved`,{room:t}),this._back()}catch(e){R(this,`hub-error`,{message:N(e)})}finally{this._saving=!1}}}_openDelete(){this.renderRoot.querySelector(`#confirm-delete`)?.showModal()}async _onDialogClose(e){let t=e.target,n=t.returnValue;if(t.returnValue=``,n===`delete`&&this.roomId){this._saving=!0;try{await dt(this.hass,this.entryId,this.roomId),R(this,`room-deleted`,{roomId:this.roomId}),this._back()}catch(e){R(this,`hub-error`,{message:N(e)})}finally{this._saving=!1}}}_renderTrvConflicts(){let e=(this.status?.rooms.find(e=>e.id===this.roomId)?.trvs??[]).filter(e=>e.conflict);return e.length?S`<div class="banner" role="note">
      <ul>
        ${e.map(e=>S`<li>
              ${e.name||K(this.hass,e.entity_id)} is also controlled by
              ${e.conflict}. Let only one integration control a radiator valve.
            </li>`)}
      </ul>
    </div>`:w}_renderNumber(e,t,n,r,i){return S`<div class="field">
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
      ${r.help?S`<span id=${`${e}-help`} class="hint">${r.help}</span>`:w}
    </div>`}_renderSchedule(){let e=this._room,t=e.schedule??Q(),n=V(this.hass),r=`${this.basePath}/schedule/${encodeURIComponent(e.id??``)}`,i=tn(t)?`No comfort periods yet: in Auto mode this room stays at its eco temperature.`:k.map(e=>`${$(n,e,`short`)} ${t[e].length?t[e].map(e=>`${e.start}–${e.end}`).join(`, `):`eco`}`).join(`; `);return S`<section class="schedule" aria-labelledby="sched-head">
      <div class="sched-top">
        <h3 id="sched-head">Week schedule</h3>
        ${this._isNew?w:S`<a
              class="btn"
              href=${r}
              @click=${e=>{e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),R(this,`hub-navigate`,{path:r}))}}
              >${J(Ue)} Edit schedule</a
            >`}
      </div>
      ${tn(t)?w:S`<div class="week" aria-hidden="true">
            ${rn()}
            ${k.map(e=>S`<div class="week-row">
                <span>${$(n,e,`short`)}</span>${nn(t[e])}
              </div>`)}
          </div>`}
      <p class="hint">${i}</p>
      ${this._isNew?S`<p class="hint">Save the room first to edit its schedule.</p>`:this._dirty?S`<p class="hint">Save this form before editing the schedule, or your changes are lost.</p>`:w}
    </section>`}render(){let e=S`<div class="head">
      <button class="icon-btn" type="button" aria-label="Back to overview" @click=${this._back}>
        ${J(He)}
      </button>
      <h2 id="editor-title">${this._isNew?`Add room`:`Edit ${this._room.name||`room`}`}</h2>
    </div>`;if(this._notFound)return S`<div class="card">
        ${e}
        <p>This room no longer exists.</p>
      </div>`;let t=this._room,n=!this.isAdmin||this._saving,r=this.hass.config.unit_system?.temperature??`°C`;return S`<form class="card" aria-labelledby="editor-title" novalidate @submit=${this._submit}>
        ${e}
        ${this.isAdmin?w:S`<p class="banner" role="note">Only administrators can change rooms.</p>`}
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
            .filters=${sn}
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
            .filters=${cn}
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
            .filters=${ln}
            .areaId=${t.area_id}
            ?disabled=${n}
            @value-changed=${e=>this._patch({window_sensors:e.detail.value})}
          ></adlar-picker>

          ${t.trvs.length?S`<details ?open=${Object.keys(t.valve_entities).length>0}>
                <summary>Valve position overrides (${Object.keys(t.valve_entities).length})</summary>
                <p class="hint">
                  The valve opening is detected automatically from the TRV (for example Zigbee2MQTT
                  or ZHA "pi_heating_demand" / "position"). Pick an entity only if detection fails.
                </p>
                ${t.trvs.map(e=>S`<adlar-picker
                    kind="entity"
                    label=${`Valve % for ${K(this.hass,e)}`}
                    .hass=${this.hass}
                    .value=${t.valve_entities[e]??null}
                    .filters=${un}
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
            ${an.map(e=>S`<div class="radio">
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
            ${Bt({id:`use-presence`,checked:t.use_presence,disabled:n,labelledby:`presence-label`,onChange:e=>this._patch({use_presence:e})})}
          </div>

          <div class="switch-row">
            <div>
              <span id="comp-label" class="label">Sensor compensation</span>
              <p id="comp-help" class="hint">
                Offsets each valve's setpoint by the difference between its own reading and the room
                sensor, so the room (not the radiator) reaches the target.
              </p>
            </div>
            ${Bt({id:`compensation`,checked:t.trv_compensation,disabled:n,labelledby:`comp-label`,onChange:e=>this._patch({trv_compensation:e})})}
          </div>
        </fieldset>

        <div class="actions">
          ${!this._isNew&&this.isAdmin?S`<button class="btn danger" type="button" ?disabled=${this._saving} @click=${this._openDelete}>
                ${J(Ke)} Delete room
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
            changed.
          </p>
          <div class="actions">
            <button class="btn" value="cancel" autofocus>Cancel</button>
            <button class="btn danger" value="delete">Delete</button>
          </div>
        </form>
      </dialog>`}static{this.styles=[L,o`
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
    `]}};customElements.get(`adlar-room-editor`)||customElements.define(`adlar-room-editor`,fn);var pn=[{value:`valve_led`,label:`Valve-led`,help:`Raises the flow temperature when the most-open valve is fully open and its room is still cold; lowers it when all valves throttle. Needs valve position from the TRVs.`},{value:`deficit`,label:`Room deficit`,help:`Uses how far the rooms are below target (weighted) with the existing adaptive control. For TRVs that do not report a valve position.`},{value:`off`,label:`Off`,help:`The hub only drives the radiator valves; the heat pump setpoint is left alone.`}],mn=[{domain:`person`},{domain:`device_tracker`},{domain:`binary_sensor`,device_class:[`occupancy`,`presence`]}],hn=[{value:`next_change`,label:`Until the next schedule change (2 hours without a schedule)`},{value:`2h`,label:`2 hours`},{value:`4h`,label:`4 hours`},{value:`permanent`,label:`Until cleared`}],gn=[{key:`away_temp`,label:`Away temperature`,unit:`°C`,min:5,max:30,step:.5,help:`Target for rooms that follow presence while nobody is home.`},{key:`away_delay_min`,label:`Away delay`,unit:`min`,min:0,max:1440,step:1,help:`Everyone must be gone this long before the house counts as away.`}],_n=[{key:`holiday_temp`,label:`Holiday temperature`,unit:`°C`,min:5,max:30,step:.5,help:`Frost protection target for all rooms while holiday mode is on.`}],vn=[{title:`Flow temperature`,fields:[{key:`valve_target_pct`,label:`Valve target`,unit:`%`,min:30,max:100,step:1,help:`Aim to keep the most-open calling valve around this opening.`},{key:`flow_step_c`,label:`Flow step`,unit:`°C`,min:.1,max:5,step:.1,help:`Largest setpoint change per control step.`},{key:`control_interval_min`,label:`Control interval`,unit:`min`,min:1,max:60,step:1,help:`How often the flow temperature is re-evaluated.`}]},{title:`Heat pump protection`,fields:[{key:`min_run_min`,label:`Minimum run time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating off sooner than this after it started.`},{key:`min_off_min`,label:`Minimum off time`,unit:`min`,min:0,max:180,step:1,help:`Never switch heating back on sooner than this after it stopped.`}]},{title:`Windows`,fields:[{key:`window_open_delay_s`,label:`Window open delay`,unit:`s`,min:0,max:3600,step:1,help:`A window must stay open this long before the room's valves close.`},{key:`window_close_delay_s`,label:`Window close delay`,unit:`s`,min:0,max:3600,step:1,help:`Wait this long after the window closes before heating resumes.`}]},{title:`Boost`,fields:[{key:`boost_minutes`,label:`Boost length`,unit:`min`,min:5,max:480,step:5,help:`How long the Boost button lasts.`},{key:`boost_delta_c`,label:`Boost increase`,unit:`°C`,min:.5,max:5,step:.5,help:`Added to the room's target during a boost.`}]}],yn=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},isAdmin:{attribute:!1},_draft:{state:!0},_saving:{state:!0},_message:{state:!0}}}constructor(){super(),this.isAdmin=!1,this._draft=null,this._saving=!1,this._message=``,Y(this)}get _settings(){return this._draft??this.config.settings}_set(e,t){this._draft={...this._settings,[e]:t},this._message=``}async _submit(e){e.preventDefault();let t=e.target;if(!t.checkValidity())t.reportValidity(),t.querySelector(`:invalid`)?.focus();else{this._saving=!0;try{let e=await at(this.hass,this.entryId,this._settings);this._draft=null,this._message=`Settings saved.`,R(this,`config-changed`,{config:e})}catch(e){R(this,`hub-error`,{message:N(e)})}finally{this._saving=!1}}}_renderNumber(e){let t=`s-${e.key}`;return S`<div class="field">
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
    </div>`}render(){let e=this._settings;return S`<form class="card" aria-labelledby="settings-title" @submit=${this._submit} novalidate>
      <h2 id="settings-title">Settings</h2>
      ${this.isAdmin?w:S`<p class="banner" role="note">Only administrators can change these settings.</p>`}
      <fieldset class="plain" ?disabled=${!this.isAdmin||this._saving}>
        <fieldset>
          <legend>Flow control</legend>
          ${pn.map(t=>S`<div class="radio">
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

        ${vn.map(e=>S`<fieldset>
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
            .filters=${mn}
            ?disabled=${!this.isAdmin||this._saving}
            @value-changed=${e=>this._set(`presence_entities`,e.detail.value)}
          ></adlar-picker>
          <div class="grid">${gn.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Holiday</legend>
          <div class="grid">${_n.map(e=>this._renderNumber(e))}</div>
        </fieldset>

        <fieldset>
          <legend>Manual changes (+/− and thermostat)</legend>
          <p class="hint">How long a target set with +/− or the room thermostat lasts.</p>
          ${hn.map(t=>S`<div class="radio">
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
        ${this._draft?S`<button class="btn" type="button" @click=${()=>this._draft=null}>
              Discard changes
            </button>`:w}
        <button class="btn primary" type="submit" ?disabled=${!this.isAdmin||this._saving}>
          ${this._saving?`Saving…`:`Save settings`}
        </button>
      </div>
    </form>`}static{this.styles=[L,o`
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
    `]}};customElements.get(`adlar-hub-settings`)||customElements.define(`adlar-hub-settings`,yn);var bn=(e,t)=>JSON.stringify($t(e))===JSON.stringify($t(t)),xn=class extends O{static{this.properties={hass:{attribute:!1},entryId:{attribute:!1},config:{attribute:!1},roomId:{attribute:!1},isAdmin:{attribute:!1},basePath:{attribute:!1},_selected:{state:!0},_draft:{state:!0},_base:{state:!0},_touched:{state:!0},_submitted:{state:!0},_saving:{state:!0},_message:{state:!0},_copyFrom:{state:!0}}}constructor(){super(),this._routeFor=void 0,this.roomId=null,this.isAdmin=!1,this.basePath=``,this._selected=null,this._draft=Q(),this._base=Q(),this._touched=new Set,this._submitted=!1,this._saving=!1,this._message=``,this._copyFrom=null}get _room(){return this.config.rooms.find(e=>e.id===this._selected)}get _dirty(){return!bn(this._draft,this._base)}willUpdate(e){e.has(`roomId`)&&this._routeFor!==this.roomId?(this._routeFor=this.roomId,this._load(this.roomId??this.config?.rooms[0]?.id??null)):e.has(`config`)&&this.config&&(this._room?!bn(this._room.schedule,this._base)&&!this._dirty&&this._load(this._selected):this._load(this.config.rooms[0]?.id??null))}_load(e){this._selected=e;let t=this._room;this._base=Xt(t?.schedule??Q()),this._draft=Xt(this._base),this._touched=new Set,this._submitted=!1,this._message=``}_lang(){return V(this.hass)}_setDay(e,t){this._draft={...this._draft,[e]:t},this._message=``}_edit(e,t,n,r){let i=n===`end`&&r===`00:00`?`24:00`:r;this._setDay(e,this._draft[e].map((e,r)=>r===t?{...e,[n]:i}:e))}async _add(e){let t=en(this._draft[e]);t&&(this._setDay(e,[...this._draft[e],t]),this._message=`Period added to ${$(this._lang(),e)}.`,await this.updateComplete,this.renderRoot.querySelector(`#p-${e}-${this._draft[e].length-1}-start`)?.focus())}async _remove(e,t){let n=this._draft[e].filter((e,n)=>n!==t);this._setDay(e,n),this._touched=new Set(this._touched).add(e),this._message=`Period removed from ${$(this._lang(),e)}.`,await this.updateComplete;let r=Math.min(t,n.length-1);this.renderRoot.querySelector(r>=0?`#p-${e}-${r}-remove`:`#add-${e}`)?.focus()}_touch(e){this._touched.has(e)||(this._touched=new Set(this._touched).add(e))}_openCopyDay(e){this._copyFrom=e;let t=this.renderRoot.querySelector(`#copy-day`);t?.querySelector(`form`)?.reset(),t?.showModal()}_copyDay(e){let t=this._copyFrom,n=e.target;if(e.submitter?.value!==`copy`||!t)return;let r=new FormData(n).getAll(`day`);if(!r.length)return;let i={...this._draft};for(let e of r)i[e]=this._draft[t].map(e=>({...e}));this._draft=i;let a=this._lang();this._message=`Copied ${$(a,t)} to ${r.map(e=>$(a,e)).join(`, `)}. Save to apply.`}_openCopyRooms(){if(!this._validate())return;let e=this.renderRoot.querySelector(`#copy-rooms`);e?.querySelector(`form`)?.reset(),e?.showModal()}async _copyRooms(e){if(e.submitter?.value!==`copy`)return;let t=new FormData(e.target).getAll(`room`),n=$t(this._draft),r=[];this._saving=!0;try{for(let e of t){let t=this.config.rooms.find(t=>t.id===e);if(!t)continue;let i=await ct(this.hass,this.entryId,{...t,schedule:n});R(this,`room-saved`,{room:i}),r.push(i.name)}this._message=r.length?`Schedule copied to ${r.join(`, `)}.`:``}catch(e){this._message=r.length?`Schedule copied to ${r.join(`, `)} only.`:``,R(this,`hub-error`,{message:N(e)})}finally{this._saving=!1}}_validate(){return Qt(this._draft)?!0:(this._submitted=!0,this._message=`Fix the highlighted periods first.`,this.updateComplete.then(()=>this.renderRoot.querySelector(`[aria-invalid="true"]`)?.focus()),!1)}async _submit(e){e.preventDefault();let t=this._room;if(t&&this._validate()){this._saving=!0;try{let e=await ct(this.hass,this.entryId,{...t,schedule:$t(this._draft)});R(this,`room-saved`,{room:e}),this._base=Xt(e.schedule),this._draft=Xt(e.schedule),this._touched=new Set,this._submitted=!1,this._message=`Schedule saved.`}catch(e){R(this,`hub-error`,{message:N(e)})}finally{this._saving=!1}}}async _useAuto(){let e=this._room;if(e?.id)try{await pt(this.hass,this.entryId,e.id,`auto`),R(this,`room-saved`,{room:{...e,mode:`auto`}}),this._message=`${e.name} now follows its schedule.`}catch(e){R(this,`hub-error`,{message:N(e)})}}_selectRoom(e){let t=e.target;if(this._dirty&&!confirm(`Discard unsaved schedule changes?`)){t.value=this._selected??``;return}let n=t.value;this._load(n),this._routeFor=n,R(this,`hub-navigate`,{path:`${this.basePath}/schedule/${encodeURIComponent(n)}`,keepFocus:!0})}_renderDay(e,t){let n=$(this._lang(),e),r=this._draft[e],i=this._submitted||this._touched.has(e)?Zt(r):[],a=`d-${e}`;return S`<li class="day" aria-labelledby=${a}>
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
          ?disabled=${t||!en(r)}
          @click=${()=>this._add(e)}
        >
          ${J(Ze)}<span class="btn-text">Add</span><span class="visually-hidden"> period to ${n}</span>
        </button>
        <button
          class="btn small-btn"
          type="button"
          ?disabled=${t}
          @click=${()=>this._openCopyDay(e)}
        >
          ${J(Ge)}<span class="btn-text">Copy</span><span class="visually-hidden"> ${n}</span><span class="btn-text">&nbsp;to…</span>
        </button>
      </div>
      ${nn(r)}
      ${r.length?S`<ol class="periods" @change=${()=>this._touch(e)}>
            ${r.map((r,a)=>{let o=i[a]??null,s=`p-${e}-${a}`,c=`${s}-err`,l=`period ${a+1}, ${n}`;return S`<li>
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
                  ${J(Ke)}
                </button>
                ${o?S`<p id=${c} class="error-text">${o.message}</p>`:w}
              </li>`})}
          </ol>`:w}
    </li>`}render(){let e=this.config.rooms,t=S`<button
      class="icon-btn"
      type="button"
      aria-label="Back to overview"
      @click=${()=>R(this,`hub-navigate`,{path:this.basePath||`/`})}
    >
      ${J(He)}
    </button>`;if(!e.length)return S`<div class="card">
        <div class="head">${t}<h2>Schedule</h2></div>
        <p>Add a room first; each room has its own week schedule.</p>
      </div>`;let n=this._room,r=!this.isAdmin||this._saving,i=this._lang(),a=e.filter(e=>e.id!==this._selected);return S`<form class="card" aria-labelledby="sched-title" novalidate @submit=${this._submit}>
        <div class="head">
          ${t}
          <h2 id="sched-title">Schedule</h2>
          <label class="visually-hidden" for="room">Room</label>
          <select id="room" class="room-select" .value=${this._selected??``} @change=${this._selectRoom}>
            ${e.map(e=>S`<option value=${e.id??``} ?selected=${e.id===this._selected}>${e.name}</option>`)}
          </select>
        </div>
        ${this.isAdmin?w:S`<p class="banner" role="note">Only administrators can change schedules.</p>`}
        <p class="muted intro">
          Comfort periods per day; outside them the room is at its eco temperature. Up to
          ${6} periods per day.
        </p>
        ${n&&n.mode!==`auto`?S`<div class="banner" role="note">
              <p>${n.name} is not in Auto mode, so it does not follow this schedule yet.</p>
              ${this.isAdmin?S`<button class="btn" type="button" @click=${this._useAuto}>Use schedule</button>`:w}
            </div>`:w}
        <div class="legend" aria-hidden="true">
          <span>Comfort</span><span class="eco">Eco</span>
        </div>
        <p id="end-hint" class="hint">An end time of 00:00 means midnight at the end of the day.</p>
        ${rn()}
        <fieldset class="plain" ?disabled=${r}>
          <legend class="visually-hidden">Week schedule for ${n?.name??``}</legend>
          <ul class="days">
            ${k.map(e=>this._renderDay(e,r))}
          </ul>
        </fieldset>
        <div class="actions">
          <p role="status" class="muted">${this._message}</p>
          ${a.length&&this.isAdmin?S`<button class="btn" type="button" ?disabled=${r} @click=${this._openCopyRooms}>
                ${J(Ge)} Copy to rooms…
              </button>`:w}
          ${this._dirty?S`<button class="btn" type="button" ?disabled=${this._saving} @click=${()=>this._load(this._selected)}>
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
            ${k.filter(e=>e!==this._copyFrom).map(e=>S`<label class="check"><input type="checkbox" name="day" value=${e} />${$(i,e)}</label>`)}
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
            ${a.map(e=>S`<label class="check"><input type="checkbox" name="room" value=${e.id??``} />${e.name}</label>`)}
          </fieldset>
          <div class="actions">
            <button class="btn" value="cancel" formnovalidate>Cancel</button>
            <button class="btn primary" value="copy">Copy and save</button>
          </div>
        </form>
      </dialog>`}static{this.styles=[L,o`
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
    `]}};customElements.get(`adlar-schedule-editor`)||customElements.define(`adlar-schedule-editor`,xn);var Sn=`adlar-heating-panel:entry`,Cn=1e3,wn=3e4,Tn=()=>{try{return localStorage.getItem(Sn)}catch{return null}},En=e=>{try{localStorage.setItem(Sn,e)}catch{}},Dn=class extends O{static{this.properties={hass:{attribute:!1},narrow:{type:Boolean},route:{attribute:!1},panel:{attribute:!1},_entries:{state:!0},_entryId:{state:!0},_config:{state:!0},_status:{state:!0},_error:{state:!0},_loadError:{state:!0},_reconnecting:{state:!0},_localPath:{state:!0}}}constructor(){super(),this._unsub=null,this._subscribedEntry=null,this._entriesRequested=!1,this._retryDelay=0,this._refreshOnStatus=!1,this._configSeq=0,this._onReady=()=>{this._retryDelay=0,this._resubscribe()},this._readyConn=null,this.narrow=!1,this._entries=null,this._entryId=null,this._config=null,this._status=null,this._error=``,this._loadError=``,this._localPath=``,this._reconnecting=!1,Y(this)}connectedCallback(){super.connectedCallback(),zt(),this.hass&&this._entryId&&this._subscribe()}disconnectedCallback(){super.disconnectedCallback(),clearTimeout(this._retryTimer),this._retryTimer=void 0,this._unsubscribe(),this._readyConn?.removeEventListener?.(`ready`,this._onReady),this._readyConn=null}willUpdate(e){if(e.has(`hass`)&&this.hass){this._entriesRequested||(this._entriesRequested=!0,this._loadEntries());let e=this.hass.connection;this.isConnected&&e!==this._readyConn&&(this._readyConn?.removeEventListener?.(`ready`,this._onReady),e.addEventListener?.(`ready`,this._onReady),this._readyConn=e)}}async _loadEntries(){try{let e=await rt(this.hass);this._entries=e;let t=Tn(),n=e.find(e=>e.entry_id===t)??e[0];n&&await this._selectEntry(n.entry_id)}catch(e){this._loadError=N(e),this._entries=[]}}async _selectEntry(e){this._entryId=e,this._config=null,this._status=null,this._loadError=``,this._configVersion=void 0,this._retryDelay=0,En(e),this._resubscribe(),await this._loadConfig(!0)}async _loadConfig(e=!1){let t=this._entryId;if(!t)return;let n=++this._configSeq;try{let e=await it(this.hass,t);n===this._configSeq&&this._entryId===t&&(this._config=e,this._loadError=``)}catch(r){if(n!==this._configSeq||this._entryId!==t)return;e||!this._config?this._loadError=N(r):this._refreshOnStatus=!0}}_onStatus(e){this._reconnecting&&=!1,this._retryDelay=0;let t=e.config_version,n=t!==void 0&&this._configVersion!==void 0&&t!==this._configVersion;this._configVersion=t,(this._refreshOnStatus||n)&&(this._refreshOnStatus=!1,this._loadConfig()),this._status=e}_subscribe(){let e=this._entryId;if(!e||!this.hass||!this.isConnected||this._unsub&&this._subscribedEntry===e)return;this._unsubscribe(),clearTimeout(this._retryTimer),this._retryTimer=void 0,this._subscribedEntry=e;let t=ht(this.hass,e,e=>{this._unsub===t&&(e.closed||!e.status?this._lost(t):this._onStatus(e.status))});this._unsub=t,t.catch(()=>{this._unsub===t&&this._lost(t)})}_resubscribe(){this._unsubscribe(),this._refreshOnStatus=this._config!==null,this._subscribe()}_lost(e){if(this._unsub!==e)return;this._unsub=null,this._subscribedEntry=null,e.then(e=>e()).catch(()=>void 0),this._reconnecting=!0,this._refreshOnStatus=!0,this._retryDelay=this._retryDelay?Math.min(this._retryDelay*2,wn):Cn;let t=this._retryDelay*(.8+Math.random()*.4);clearTimeout(this._retryTimer),this._retryTimer=setTimeout(()=>{this._retryTimer=void 0,this._subscribe()},t)}_unsubscribe(){let e=this._unsub;this._unsub=null,this._subscribedEntry=null,e&&e.then(e=>e()).catch(()=>void 0)}_onRoomSaved(e){if(!this._config||!e.id)return;let t=this._config.rooms.some(t=>t.id===e.id)?this._config.rooms.map(t=>t.id===e.id?e:t):[...this._config.rooms,e];this._config={...this._config,rooms:t}}_onRoomDeleted(e){this._config&&={...this._config,rooms:this._config.rooms.filter(t=>t.id!==e)}}get _basePath(){return this.route?.prefix??``}get _path(){return this.route?this.route.path:this._localPath}_view(){let e=this._path.split(`/`).filter(Boolean);if(e[0]===`settings`)return{name:`settings`};if(e[0]===`schedule`)return{name:`schedule`,roomId:e[1]?decodeURIComponent(e[1]):null};if(e[0]===`room`){let t=e[1]?decodeURIComponent(e[1]):`new`;return{name:`room`,roomId:t===`new`?null:t}}return{name:`overview`}}_go(e,t=!1){this.route?St(e):this._localPath=e.slice(this._basePath.length),t||this.updateComplete.then(()=>this.renderRoot.querySelector(`main`)?.focus({preventScroll:!1}))}_linkClick(e,t){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this._go(t))}_renderMenuButton(){return this.narrow?z(`ha-menu-button`)?S`<ha-menu-button .hass=${this.hass} .narrow=${this.narrow}></ha-menu-button>`:S`<button
      class="icon-btn"
      type="button"
      aria-label="Open sidebar"
      @click=${()=>R(this,`hass-toggle-menu`)}
    >
      ${J(Je)}
    </button>`:w}_renderHeader(e){let t=this._basePath,n=[{href:t||`/`,label:`Overview`,current:e.name===`overview`||e.name===`room`},{href:`${t}/schedule`,label:`Schedule`,current:e.name===`schedule`},{href:`${t}/settings`,label:`Settings`,current:e.name===`settings`}],r=this._entries??[];return S`<header class="toolbar">
      ${this._renderMenuButton()}
      <h1 class="title">Heating</h1>
      ${r.length>1?S`<label class="visually-hidden" for="entry">Heat pump</label>
            <select
              id="entry"
              class="entry"
              @change=${e=>this._selectEntry(e.target.value)}
            >
              ${r.map(e=>S`<option value=${e.entry_id} ?selected=${e.entry_id===this._entryId}>
                    ${e.title}
                  </option>`)}
            </select>`:w}
      <nav aria-label="Heating panel">
        ${n.map(e=>S`<a
            href=${e.href}
            aria-current=${e.current?`page`:`false`}
            @click=${t=>this._linkClick(t,e.href)}
            >${e.label}</a
          >`)}
      </nav>
    </header>`}_renderBody(e){if(this._entries===null||this._entryId&&!this._config&&!this._loadError)return S`<p class="center muted" role="status">Loading…</p>`;if(this._loadError)return S`<div class="banner error" role="alert">
        <div>
          <p><strong>The heating hub could not be loaded.</strong></p>
          <p>${this._loadError}</p>
        </div>
      </div>`;if(!this._entryId||!this._config)return S`<div class="card">
        <h2>No heating hub</h2>
        <p class="muted">
          The heating hub is available for Adlar Aurora heat pumps with space heating. Add an Aurora
          with the Adlar Heat Pump integration to get started.
        </p>
      </div>`;let t=this.hass.user?.is_admin??!1;switch(e.name){case`settings`:return S`<adlar-hub-settings
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .isAdmin=${t}
        ></adlar-hub-settings>`;case`schedule`:return S`<adlar-schedule-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-schedule-editor>`;case`room`:return S`<adlar-room-editor
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .roomId=${e.roomId}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-room-editor>`;default:return S`<adlar-hub-overview
          .hass=${this.hass}
          .entryId=${this._entryId}
          .config=${this._config}
          .status=${this._status}
          .isAdmin=${t}
          .basePath=${this._basePath}
        ></adlar-hub-overview>`}}render(){let e=this._view();return S`
      ${this._renderHeader(e)}
      <main
        tabindex="-1"
        @hub-error=${e=>this._error=e.detail.message}
        @hub-navigate=${e=>this._go(e.detail.path,e.detail.keepFocus)}
        @config-changed=${e=>this._config=e.detail.config}
        @room-saved=${e=>this._onRoomSaved(e.detail.room)}
        @room-deleted=${e=>this._onRoomDeleted(e.detail.roomId)}
      >
        <div class="alert-slot" role="alert">${this._error?S`<div class="banner error">
              <p>${this._error}</p>
              <button
                class="icon-btn dismiss"
                type="button"
                aria-label="Dismiss error"
                @click=${()=>this._error=``}
              >
                ${J(We)}
              </button>
            </div>`:w}</div>
        <p class="reconnect muted" role="status">${this._reconnecting?`Live status lost; reconnecting to the heating hub…`:``}</p>
        ${this._renderBody(e)}
      </main>
    `}static{this.styles=[L,o`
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
    `]}};customElements.get(`adlar-heating-panel`)||customElements.define(`adlar-heating-panel`,Dn);