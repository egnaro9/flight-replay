// flightreplay viewer - WebXR VR support, comfort rig, and 3D diegetic telemetry HUD.
import * as THREE from 'three';

export class SimVRController {
  constructor(renderer, scene, camera, container) {
    this.renderer = renderer;
    this.scene = scene;
    this.camera = camera;
    this.container = container;
    this.supported = false;
    this.presenting = false;
    this.session = null;
    this.btn = null;
    this.onFrame = null;

    // Comfort VR rig: holds the XR camera so head tracking stays natural and horizon-stabilized
    this.rig = new THREE.Group();
    this.rig.name = 'vrRig';
    this.scene.add(this.rig);

    // 3D floating diegetic telemetry HUD panel (visible only while presenting in XR)
    this._hudCanvas = document.createElement('canvas');
    this._hudCanvas.width = 512;
    this._hudCanvas.height = 240;
    this._hudCtx = this._hudCanvas.getContext('2d');
    this._hudTex = new THREE.CanvasTexture(this._hudCanvas);
    this._hudTex.colorSpace = THREE.SRGBColorSpace;
    this._hudMat = new THREE.MeshBasicMaterial({
      map: this._hudTex,
      transparent: true,
      opacity: 0.92,
      depthWrite: false,
      depthTest: false,
    });
    this._hudMesh = new THREE.Mesh(new THREE.PlaneGeometry(0.00115, 0.00054), this._hudMat);
    // Positioned slightly below and forward inside the VR rig
    this._hudMesh.position.set(0, -0.00048, -0.00165);
    this._hudMesh.rotation.x = -0.22;
    this._hudMesh.visible = false;
    this._hudMesh.renderOrder = 20;
    this.rig.add(this._hudMesh);
    this._lastHudDraw = 0;

    this._initSupportCheck();
  }

  async _initSupportCheck() {
    if (typeof navigator === 'undefined' || !navigator.xr || !navigator.xr.isSessionSupported) return;
    try {
      const ok = await navigator.xr.isSessionSupported('immersive-vr');
      if (!ok) return;
      this.supported = true;
      this._injectButton();
    } catch (_) {
      // Non-VR or restricted context: stay cleanly silent
    }
  }

  _injectButton() {
    if (this.btn || !this.container) return;
    const btn = document.createElement('button');
    btn.id = 'vr-btn';
    btn.className = 'vr-btn';
    btn.type = 'button';
    btn.textContent = 'ENTER VR';
    btn.setAttribute('aria-label', 'Enter WebXR VR mode');
    btn.addEventListener('click', () => this.toggleSession());
    this.container.appendChild(btn);
    this.btn = btn;
    const moreVr = document.getElementById('more-vr-btn');
    if (moreVr) {
      moreVr.hidden = false;
      moreVr.addEventListener('click', () => this.toggleSession());
    }
  }

  async toggleSession() {
    if (!this.supported || !navigator.xr) return;
    if (this.session) {
      await this.session.end();
      return;
    }
    try {
      const session = await navigator.xr.requestSession('immersive-vr', {
        optionalFeatures: ['local-floor', 'bounded-floor'],
      });
      this.session = session;
      this.presenting = true;
      if (this.btn) this.btn.textContent = 'EXIT VR';

      // Attach camera to VR comfort rig
      this.rig.add(this.camera);
      this.camera.position.set(0, 0, 0);
      this.camera.quaternion.identity();
      this._hudMesh.visible = true;

      session.addEventListener('end', () => {
        this.presenting = false;
        this.session = null;
        this._hudMesh.visible = false;
        if (this.btn) this.btn.textContent = 'ENTER VR';
        // Detach camera back to scene root and restore normal rAF loop
        this.scene.add(this.camera);
        this.renderer.setAnimationLoop(null);
      });

      await this.renderer.xr.setSession(session);
      this.renderer.setAnimationLoop((time, frame) => {
        if (this.onFrame) this.onFrame(time, frame);
      });
    } catch (_) {
      this.presenting = false;
      this.session = null;
      if (this.btn) this.btn.textContent = 'ENTER VR';
    }
  }

  /**
   * Position the VR comfort rig smoothly with zero camera shake and horizon-stabilized orientation.
   */
  updateRig(pos, lookTarget, upVec, simInfo, flightTitle, wall) {
    if (!this.renderer.xr.isPresenting) return;
    this.rig.position.copy(pos);
    // Horizon-stabilized basis: keep rig +Y aligned with local upVec so head tracking stays comfortable
    this.rig.up.copy(upVec).normalize();
    this.rig.lookAt(lookTarget);
    this._hudMesh.visible = true;

    // Redraw 3D diegetic telemetry HUD at ~8 Hz to stay lightweight
    if (wall - this._lastHudDraw > 0.12 && simInfo) {
      this._lastHudDraw = wall;
      this._drawHud(simInfo, flightTitle || 'FLIGHT REPLAY');
    }
  }

  _drawHud(info, title) {
    const ctx = this._hudCtx;
    const W = this._hudCanvas.width, H = this._hudCanvas.height;
    ctx.clearRect(0, 0, W, H);

    // Translucent dark aerospace glass card
    ctx.fillStyle = 'rgba(7, 13, 24, 0.82)';
    ctx.strokeStyle = 'rgba(120, 185, 255, 0.45)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(6, 6, W - 12, H - 12, 16);
    ctx.fill();
    ctx.stroke();

    // Header: Flight Title + Phase badge
    ctx.fillStyle = '#e8f3ff';
    ctx.font = '700 22px system-ui, -apple-system, sans-serif';
    ctx.fillText(String(title).slice(0, 30), 24, 42);

    ctx.fillStyle = '#6ec3ff';
    ctx.font = '600 16px ui-monospace, monospace';
    ctx.fillText(String(info.phase || 'FLIGHT') + '  [' + String(info.camMode || 'CHASE').toUpperCase() + ']', 24, 68);

    // Telemetry grid
    const fmt = (v, dec, unit) => (typeof v === 'number' && isFinite(v)) ? v.toFixed(dec) + ' ' + unit : '--';
    const items = [
      ['SPEED', fmt(info.speedKmh, 0, 'km/h')],
      ['ALTITUDE', fmt(info.altKm, 1, 'km')],
      ['PROPER G', fmt(info.properG, 2, 'g')],
      ['DYN PRESS', fmt(info.qKpa, 1, 'kPa')],
    ];
    for (let i = 0; i < items.length; i++) {
      const col = i % 2, row = Math.floor(i / 2);
      const x = 24 + col * 240;
      const y = 108 + row * 52;
      ctx.fillStyle = 'rgba(165, 195, 230, 0.72)';
      ctx.font = '600 13px ui-monospace, monospace';
      ctx.fillText(items[i][0], x, y);
      ctx.fillStyle = '#ffffff';
      ctx.font = '700 22px ui-monospace, monospace';
      ctx.fillText(items[i][1], x, y + 24);
    }

    // Honest provenance footer
    ctx.fillStyle = 'rgba(145, 180, 220, 0.78)';
    ctx.font = '500 12px ui-monospace, monospace';
    ctx.fillText('READ TELEMETRY vs MODELLED (FAIL-CLOSED WEBCAST EXTRACTION)', 24, H - 18);

    this._hudTex.needsUpdate = true;
  }
}
