"use strict";

(() => {
  const active = new WeakMap();
  const sampleMs = 850;

  function element(tag, className) {
    const node = document.createElement(tag);
    node.className = className;
    return node;
  }

  function svg(tag, attributes) {
    const node = document.createElementNS("http://www.w3.org/2000/svg",tag);
    for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
    return node;
  }

  function attach(fig, svgChart, points, {left,width,baseline,height,max}) {
    active.get(fig)?.();
    if (!Array.isArray(points) || points.length < 2 || ![left,width,baseline,height,max].every(Number.isFinite) ||
        width <= 0 || height <= 0 || max < 0 || !points.every(p=>p && typeof p.label === "string" &&
          p.label.trim() && [p.issued,p.returned].every(n=>Number.isSafeInteger(n) && n >= 0 && n <= max))) return;

    const controls = element("div","sp-playback");
    controls.setAttribute("role","group");
    controls.setAttribute("aria-label","Recorded gear movement replay");
    const toggle = element("button","sp-playback-toggle");
    toggle.type = "button";
    const scrub = element("input","sp-playback-scrub");
    scrub.type = "range";
    scrub.min = "0";
    scrub.max = String(points.length-1);
    scrub.step = "1";
    scrub.setAttribute("aria-label","Select a recorded hour or date");
    const readout = element("div","sp-playback-readout");
    const time = element("strong","sp-playback-time");
    const issued = element("span","sp-replay-issued");
    const returned = element("span","sp-replay-returned");
    readout.append(time,issued,returned);
    controls.append(toggle,readout,scrub);
    const values = fig.querySelector(".sp-trace-values");
    if (values) values.before(controls);
    else fig.append(controls);

    const graphic = svg("g",{"class":"sp-play-overlay","aria-hidden":"true","pointer-events":"none"});
    const line = svg("line",{"class":"sp-playhead",y1:baseline-height,y2:baseline,
      stroke:"currentColor","stroke-opacity":".52","stroke-dasharray":"2 3"});
    // A ring and a solid centre keep both series visible when their counts coincide.
    const issueCursor = svg("circle",{"class":"sp-play-cursor","data-series":"issued",
      r:"5",fill:"none",stroke:"#ff904f","stroke-width":"2"});
    const returnCursor = svg("circle",{"class":"sp-play-cursor","data-series":"returned",
      r:"3",fill:"#77e2cb",stroke:"#153d37","stroke-width":"1"});
    graphic.append(line,issueCursor,returnCursor);
    svgChart.append(graphic);

    const events = new AbortController();
    const options = {signal:events.signal};
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let index = 0;
    let timer = null;
    let playing = false;

    function show(sample) {
      index = sample;
      const point = points[index];
      const x = left+width*index/(points.length-1);
      line.setAttribute("x1",x);
      line.setAttribute("x2",x);
      for (const [cursor,n] of [[issueCursor,point.issued],[returnCursor,point.returned]]) {
        cursor.setAttribute("cx",x);
        cursor.setAttribute("cy",max ? baseline-height*n/max : baseline);
      }
      const label = /^\d{2}:\d{2}$/.test(point.label) ? point.label+" AEST" : point.label;
      time.textContent = label;
      issued.textContent = "Issued "+point.issued.toLocaleString("en-AU");
      returned.textContent = "Returned "+point.returned.toLocaleString("en-AU");
      scrub.value = String(index);
      scrub.setAttribute("aria-valuetext",label+", "+issued.textContent+", "+returned.textContent);
      toggle.textContent = playing ? "Pause" : index === points.length-1 ? "Replay" : "Play";
      toggle.dataset.state = playing ? "playing" : index === points.length-1 ? "ended" : "paused";
      controls.dataset.playing = String(playing);
    }

    function pause() {
      window.clearTimeout(timer);
      timer = null;
      playing = false;
      show(index);
    }

    function visible() {
      if (document.hidden || !fig.isConnected) return false;
      const rect = fig.getBoundingClientRect();
      return rect.height > 0 && rect.width > 0 && rect.bottom > 0 && rect.right > 0 &&
        rect.top < window.innerHeight && rect.left < window.innerWidth;
    }

    function advance() {
      if (!visible() || !playing) {pause();return;}
      const next = index+1;
      if (next === points.length-1) playing = false;
      show(next);
      timer = playing ? window.setTimeout(advance,sampleMs) : null;
    }

    toggle.addEventListener("click",()=>{
      if (playing) {pause();return;}
      if (!visible()) return;
      playing = true;
      show(index === points.length-1 ? 0 : index);
      timer = window.setTimeout(advance,sampleMs);
    },options);

    scrub.addEventListener("pointerdown",pause,options);
    scrub.addEventListener("input",()=>{
      const sample = scrub.valueAsNumber;
      pause();
      if (Number.isInteger(sample) && sample >= 0 && sample < points.length) show(sample);
    },options);
    document.addEventListener("visibilitychange",()=>{if (document.hidden) pause();},options);
    window.addEventListener("pagehide",pause,options);
    window.addEventListener("beforeprint",pause,options);
    // Playback always starts with a deliberate button press, including in reduced-motion mode.
    const motionChanged = ()=>{if (motion.matches) pause();};
    motion.addEventListener("change",motionChanged,options);
    const observer = typeof IntersectionObserver === "function" ? new IntersectionObserver(entries=>{
      if (playing && !entries[entries.length-1]?.isIntersecting) pause();
    }) : null;
    observer?.observe(fig);
    show(0);

    function cleanup() {
      window.clearTimeout(timer);
      events.abort();
      observer?.disconnect();
      controls.remove();
      graphic.remove();
      if (active.get(fig) === cleanup) active.delete(fig);
    }
    active.set(fig,cleanup);
    return cleanup;
  }

  window.MMGStoryPlayback = Object.freeze({attach});
})();
