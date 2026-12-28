(function () {
  const bundle = JSON.parse(document.getElementById("review-bundle").textContent);
  const scene = document.getElementById("scene");
  const select = document.getElementById("candidate-select");
  const details = document.getElementById("detail-text");
  const statusLine = document.getElementById("status-line");
  const skeletonLine = document.getElementById("skeleton-line");
  const candidates = bundle.candidates || [];
  const network = (bundle.search || {}).road_network_search || {};
  const rows = new Map((network.skeletons || []).map(r => [r.candidate_id, r]));
  const trials = new Map(((network.joint_search || {}).trace || []).map(t => [t.candidate_id, t]));
  const graphLayer = document.getElementById("layer-graph");
  const changesLayer = document.getElementById("layer-changes");
  const graphSummary = document.getElementById("graph-summary");
  const spaceLayer = document.getElementById("layer-space");
  const inspection = document.getElementById("inspection");
  const description = {seed:"Initial road graph", delete_link:"Remove a link", delete_run:"Remove a road",
    reconnect:"Reroute", extend_network:"Extend the network", move_run:"Move a road", insert_link:"Add a link",
    repack_curbs:"Realign parking rows"};
  if (graphLayer && candidates.some(c => c.road_graph)) {
    document.body.classList.add("graph-review");
    document.getElementById("raw-details").open = false;
    document.getElementById("graph-label").hidden = false;
    document.getElementById("layer-journeys").checked = false;
    graphLayer.addEventListener("change", render);
    changesLayer.addEventListener("change", render);
    if (spaceLayer) spaceLayer.addEventListener("change", render);
  }
  let current = 0;
  let view = { x: 0, y: 0, scale: 1 };
  let animationTimer = null;

  function currentEvidence() {
    const candidate = candidates[current] || {};
    const matches = candidate.official === true
      && typeof candidate.candidate_id === "string"
      && candidate.candidate_id === (bundle.official || {}).candidate_id;
    return {
      journeys: matches ? (bundle.journeys || []) : [],
      failures: matches ? (bundle.failures || []) : []
    };
  }
  function stopAnimation() {
    if (animationTimer !== null) clearInterval(animationTimer);
    animationTimer = null;
  }

  function escapeAttr(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }
  function escapeText(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }
  function points(poly) {
    return (poly || []).map(function (p) { return p[0] + "," + p[1]; }).join(" ");
  }
  function inspect(label, title, info, hint) {
    if (!inspection) return;
    inspection.hidden = !title;
    document.getElementById("object-label").textContent = label || "";
    document.getElementById("object-title").textContent = title || "";
    document.getElementById("object-info").textContent = info || "";
    document.getElementById("object-hint").textContent = hint || "";
  }
  // Subtract the other drawing's collinear intervals. An unchanged road
  // split by a new T junction must not appear as demolished and rebuilt.
  function difference(source, positions, overlay, other, style) {
    let markup = "";
    const epsilon = 1e-5;
    for (const edge of source.edges) {
      const a = positions.get(edge.from), b = positions.get(edge.to);
      if (!a || !b || !a.concat(b).every(Number.isFinite)) continue;
      const dx = b[0]-a[0], dy = b[1]-a[1], length = Math.hypot(dx,dy);
      if (length <= epsilon) continue;
      const x = dx/length, y = dy/length;
      const at = t => [a[0]+x*t, a[1]+y*t];
      const along = p => (p[0]-a[0])*x+(p[1]-a[1])*y;
      const onLine = p => p && Math.abs((p[1]-a[1])*x-(p[0]-a[0])*y) <= epsilon;
      const covered = [];
      for (const e of overlay.edges) {
        const c = other.get(e.from), d = other.get(e.to);
        if (!onLine(c) || !onLine(d)) continue;
        const lo = Math.max(0,Math.min(along(c),along(d)));
        const hi = Math.min(length,Math.max(along(c),along(d)));
        if (hi > lo) covered.push([lo,hi]);
      }
      const draw = (s,t) => {
        const p = at(s), q = at(t);
        return '<line class="'+style+'" x1="'+p[0]+'" y1="'+p[1]+'" x2="'+q[0]+'" y2="'+q[1]+'"/>';
      };
      let cursor = 0;
      for (const [lo,hi] of covered.sort((u,v) => u[0]-v[0])) {
        if (lo > cursor + epsilon) markup += draw(cursor,lo);
        cursor = Math.max(cursor,hi);
      }
      if (length > cursor + epsilon) markup += draw(cursor,length);
    }
    return markup;
  }
  function drawGraph(candidate, tx) {
    if (!graphLayer) return "";
    const graph = candidate.road_graph;
    const row = rows.get(candidate.candidate_id) || {};
    const parent = (rows.get(row.parent_candidate_id) || {}).road_graph;
    const show = !!graph && graphLayer.checked;
    const compare = show && !!parent && changesLayer.checked;
    document.getElementById("change-label").hidden = !show || !parent;
    graphSummary.hidden = !show;
    if (!show) return "";
    const locations = g => new Map(g.nodes.map(n => [n.id, tx(n.point)]));
    const positions = locations(graph);
    const line = (e, map, style) => {
      const a = map.get(e.from), b = map.get(e.to);
      if (!a || !b || !a.concat(b).every(Number.isFinite)) return "";
      return '<line class="' + style + '" x1="' + a[0] + '" y1="' + a[1] +
        '" x2="' + b[0] + '" y2="' + b[1] + '" data-object-id="' + escapeAttr(e.id) + '"/>';
    };
    let content = "";
    for (const e of graph.edges) {
      content += line(e, positions, "graph-edge");
      content += line(e, positions, "graph-hit");
    }
    if (compare) {
      const old = locations(parent);
      content += difference(parent, old, graph, positions, "removed-edge");
      content += difference(graph, positions, parent, old, "new-edge");
    }
    for (const n of graph.nodes) {
      const p = positions.get(n.id);
      if (!p.every(Number.isFinite)) continue;
      content += '<circle class="graph-node' + (n.gate_id ? " graph-gate" : "") +
        '" cx="' + p[0] + '" cy="' + p[1] + '" r="0.55" data-object-id="' + escapeAttr(n.id) + '"/>';
    }
    const trial = trials.get(candidate.candidate_id);
    graphSummary.textContent = (trial ? "Step " + trial.step + " · " + (description[trial.operator] || trial.operator) + "  /  " : "") +
      graph.nodes.length + " nodes · " + graph.edges.length + " links · " + graph.cycle_rank + " independent cycles" +
      (compare ? "  /  Green = added · red dashes = removed" : "");
    return content;
  }
  function boundsOf(candidate) {
    const pts = [];
    (bundle.site.boundary || []).forEach(function (p) { pts.push(p); });
    const geom = (candidate && candidate.geometry) || {};
    (geom.aisles || []).forEach(function (a) { (a.polygon || []).forEach(function (p) { pts.push(p); }); });
    (geom.stalls || []).forEach(function (s) { (s.polygon || []).forEach(function (p) { pts.push(p); }); });
    if (!pts.length) return { minX: 0, minY: 0, maxX: 100, maxY: 100 };
    const xs = pts.map(function (p) { return p[0]; });
    const ys = pts.map(function (p) { return p[1]; });
    return { minX: Math.min.apply(null, xs), minY: Math.min.apply(null, ys), maxX: Math.max.apply(null, xs), maxY: Math.max.apply(null, ys) };
  }
  function render() {
    stopAnimation();
    details.removeAttribute("data-selected");
    const candidate = candidates[current] || { geometry: { aisles: [], stalls: [] }, status: "not_solved" };
    const evidence = currentEvidence();
    document.getElementById("play-journey").disabled = evidence.journeys.length === 0;
    const b = boundsOf(candidate);
    const pad = 3;
    const w = Math.max(b.maxX - b.minX, 1) + pad * 2;
    const h = Math.max(b.maxY - b.minY, 1) + pad * 2;
    scene.setAttribute("viewBox", "0 0 " + w + " " + h);
    scene.setAttribute("data-candidate-id", candidate.candidate_id || "");
    scene.setAttribute("data-status", candidate.status || "");
    const tx = function (p) { return [(p[0] - b.minX + pad), (b.maxY - p[1] + pad)]; };
    const poly = function (arr, cls, extra) {
      const mapped = (arr || []).map(tx);
      return '<polygon class="' + cls + '" points="' + points(mapped) + '" stroke-width="0.12" ' + (extra || "") + "/>";
    };
    let html = poly(bundle.site.boundary, "boundary", 'stroke="#0f172a" fill="#ffffff"');
    (bundle.site.obstacles || []).forEach(function (o) {
      html += poly(o, "obstacle", 'stroke="#991b1b" fill="#fecaca"');
    });
    const space = candidate.official && candidate.road_graph &&
      candidate.candidate_id === (bundle.official || {}).candidate_id ? network.space_use : null;
    if (spaceLayer) document.getElementById("space-label").hidden = !space;
    if (space && spaceLayer && spaceLayer.checked) {
      for (const patch of space.unassigned) {
        const path = patch.rings.map(r => "M " + points(r.map(tx)) + " Z").join(" ");
        html += '<path fill-rule="evenodd" class="unassigned" d="'+escapeAttr(path)+'"><title>' +
          escapeText(Number(patch.area_m2).toFixed(1)) + ' m²</title></path>';
      }
    }
    if (document.getElementById("layer-aisles").checked) {
      (candidate.geometry.aisles || []).forEach(function (a) {
        html += poly(
          a.polygon,
          candidate.official ? "official" : "preview",
          'data-object-id="' + escapeAttr(a.id || "") + '" data-role="' + escapeAttr(a.role || "") + '" data-directionality="' + escapeAttr(a.directionality || "") + '"'
        );
      });
    }
    if (document.getElementById("layer-stalls").checked) {
      (candidate.geometry.stalls || []).forEach(function (s) {
        html += poly(s.polygon, "stall", 'data-object-id="' + escapeAttr(s.id || "") + '" fill="#dbeafe" stroke="#1d4ed8"');
      });
    }
    html += drawGraph(candidate, tx);
    if (document.getElementById("layer-journeys").checked) {
      evidence.journeys.forEach(function (j) {
        const traj = (j.trajectory || []).map(function (p) {
          if (Array.isArray(p)) return tx(p);
          return tx([p.x, p.y]);
        });
        if (traj.length > 1) {
          html += '<polyline class="journey" data-stall-id="' + escapeAttr(j.stall_id || "") + '" points="' + points(traj) + '" stroke-width="0.1"/>';
        }
      });
    }
    if (document.getElementById("layer-failures").checked) {
      evidence.failures.forEach(function (f) {
        html += '<text class="fail" x="2" y="2" font-size="1.2" data-object-id="' + escapeAttr(f.object_id || "") + '">' + escapeText(f.object_id || f.reason || "fail") + "</text>";
      });
    }
    html += '<circle id="vehicle-marker" class="vehicle" r="0.4" visibility="hidden"/>';
    scene.innerHTML = html;
    statusLine.textContent = "candidate " + (candidate.candidate_id || "?") + " status=" + (candidate.status || "?") + " stalls=" + (candidate.stall_count == null ? "not_evaluated" : candidate.stall_count);
    const budgetLabels = {
      repair_time_cap: "repair time limit",
      repair_time_limit: "repair time limit",
      repair_round_limit: "repair round limit",
      repair_incomplete: "repair incomplete",
      full_evaluation_limit: "full evaluation limit",
      search_time_limit: "search time limit",
      refinement_time_limit: "refinement time limit",
      road_traversal_incomplete: "road traversal validation incomplete"
    };
    const budgetReasons = (candidate.budget_reasons || []).map(function (reason) {
      return budgetLabels[reason] || String(reason);
    });
    const elapsed = typeof candidate.duration_seconds === "number"
      && Number.isFinite(candidate.duration_seconds)
      ? " after " + candidate.duration_seconds.toFixed(2) + " s" : "";
    if (candidate.status === "over_budget") {
      statusLine.textContent += ". Search stopped at its budget limit" + elapsed + ".";
    } else if (candidate.status === "not_solved") {
      statusLine.textContent += ". This candidate was not evaluated.";
    } else if (candidate.status === "stale" && candidate.not_evaluated) {
      statusLine.textContent += ". Stale snapshot; this candidate was not evaluated.";
    } else if (candidate.status === "stale" && candidate.incomplete) {
      statusLine.textContent += ". Stale snapshot; its search was incomplete" + elapsed + ".";
    }
    if (budgetReasons.length) statusLine.textContent += " Reason: " + budgetReasons.join(", ") + ".";
    if (skeletonLine) {
      skeletonLine.textContent = "family=" + (candidate.family || (bundle.official || {}).family || "-")
        + " skeleton=" + (candidate.skeleton_id || (bundle.official || {}).skeleton_id || "-")
        + " mode=" + (candidate.generation_mode || (bundle.official || {}).generation_mode || "-");
    }
    if (candidate.road_graph) {
      const id = candidate.candidate_id;
      const stats = trials.get(id);
      const base = stats && trials.get(stats.parent_candidate_id);
      const verified = stats && stats.verified_stalls;
      const operation = stats && (description[stats.operator] || stats.operator);
      statusLine.textContent = (candidate.official ? "Official" : candidate.status) + "  ·  " +
        (verified != null ? verified + " verified stalls" : "No verified count") +
        (base && verified != null ? "  ·  parent " + base.verified_stalls : "");
      const geometry = candidate.road_graph;
      const event = rows.get(id) || {};
      const count = (event.repair || {}).input_stall_count;
      inspect(operation || "Candidate", verified != null ? verified + " verified stalls" : "No verified count",
        [count != null ? "Before repair  " + count : "", "Road links  " + geometry.edges.length,
         "Independent cycles  " + geometry.cycle_rank,
         candidate.official ? "Recorded journeys  " + evidence.journeys.length : "",
         base ? "Parent  " + base.verified_stalls + " stalls" : "",
         budgetReasons.join(" · ")].filter(Boolean).join("\n"),
        candidate.official ? "Select a bay to trace its full journey, or a junction to inspect permitted turns." :
          "Candidate geometry only. Journey traces belong to the official layout.");
      if (space && spaceLayer && spaceLayer.checked) {
        const area = x => Number(x).toFixed(1) + " m²";
        inspect("Unassigned ground", area(space.unassigned_m2),
          ["Parcel  " + area(space.parcel_m2),
           "Excluded from parking  " + area(space.excluded_from_parking_m2),
           "Roads on permitted land  " + area(space.pavement_in_permitted_area_m2),
           "Bays  " + area(space.stalls_m2),
           "Largest free patch  " + area(space.largest_unassigned_m2)].join("\n"),
          "Yellow areas include maneuvering space and small gaps. Their size alone cannot establish extra capacity.");
      }
    } else {
      inspect();
    }
    const failedJunctions = evidence.failures.filter(function (f) {
      const reason = String(f.reason || f.kind || "");
      return reason.indexOf("junction") >= 0 || reason.indexOf("undeclared") >= 0;
    });
    details.textContent = JSON.stringify({
      candidate_id: candidate.candidate_id,
      status: candidate.status,
      official: candidate.official,
      family: candidate.family || (bundle.official || {}).family,
      skeleton_id: candidate.skeleton_id || (bundle.official || {}).skeleton_id,
      generation_mode: candidate.generation_mode || (bundle.official || {}).generation_mode,
      search_step: trials.get(candidate.candidate_id),
      aisles: (candidate.geometry.aisles || []).map(function (a) {
        return { id: a.id, role: a.role, directionality: a.directionality };
      }),
      checks_passed: candidate.checks_passed,
      duration_seconds: candidate.duration_seconds,
      incomplete: candidate.incomplete,
      not_evaluated: candidate.not_evaluated,
      budget_reasons: candidate.budget_reasons || [],
      failure_class: candidate.failure_class,
      score: candidate.score,
      road_traversal: candidate.road_traversal,
      failed_junctions: failedJunctions
    }, null, 2);
  }
  candidates.forEach(function (c, i) {
    const opt = document.createElement("option");
    opt.value = String(i);
    const trial = trials.get(c.candidate_id);
    opt.textContent = (trial ? trial.step + " · " + (description[trial.operator] || trial.operator) + " · " +
      (trial.verified_stalls == null ? "unverified" : trial.verified_stalls + " stalls") :
      c.road_graph ? (i + 1) + " · " + (description[(rows.get(c.candidate_id) || {}).operator] || "Proposal")
      : c.candidate_id || "candidate") + " [" + (c.status || "") + "]";
    select.appendChild(opt);
  });
  select.addEventListener("change", function () { current = Number(select.value); render(); });
  ["layer-aisles", "layer-stalls", "layer-journeys", "layer-failures"].forEach(function (id) {
    document.getElementById(id).addEventListener("change", render);
  });
  scene.addEventListener("click", function (ev) {
    const target = ev.target;
    const objectId = target.getAttribute("data-object-id") || target.getAttribute("data-stall-id");
    if (!objectId) return;
    stopAnimation();
    document.getElementById("vehicle-marker").setAttribute("visibility","hidden");
    const candidate = candidates[current];
    const graph = candidate.road_graph;
    scene.querySelectorAll(".selected,.selected-path").forEach(el => {
      if (el.classList.contains("selected-path")) el.remove();
      else el.classList.remove("selected");
    });
    target.classList.add("selected");
    const evidence = currentEvidence();
    const fail = evidence.failures.find(function (f) { return f.object_id === objectId; });
    const journey = evidence.journeys.find(function (j) { return j.stall_id === objectId; });
    const feature = graph && (graph.nodes.find(n => n.id === objectId) ||
      graph.edges.find(e => e.id === objectId) || (candidate.geometry.stalls || []).find(s => s.id === objectId));
    const movements = graph && graph.movements.filter(m => m.via === objectId || m.from === objectId || m.to === objectId);
    if (graph && feature) {
      if (feature.point) {
        inspect(feature.gate_id ? "Gate" : "Junction", feature.gate_id || feature.id,
          "Allowed movements  " + movements.length + "\n" + movements.map(m => m.kind).join(" · "),
          "A permitted turn also needs a collision-free vehicle path.");
      } else if (feature.run_id) {
        const stalls = (candidate.geometry.stalls || []).filter(s => s.served_by_aisle_id === feature.run_id);
        inspect("Road link", feature.from + " → " + feature.to, "Width  " + feature.width + " m" +
          "\nBays along this road  " + stalls.length + "\nPermitted movements  " + movements.length,
          "One continuous parking road may span several links.");
      } else {
        inspect("Parking bay", journey ? "Journey verified" : "Candidate bay",
          journey ? "Enter  " + journey.entrance_id + "\nExit  " + journey.exit_id +
          "\nTravel  " + (Number.isFinite(journey.path_length) ? journey.path_length.toFixed(1) + " m" : "recorded") : feature.id,
          journey ? "Play the journey to follow the rear axle from the gate through parking and back out." :
            "Journey playback is available on the official layout.");
      }
    }
    if (journey && journey.trajectory && journey.trajectory.length) {
      const b = boundsOf(candidate);
      const path = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
      path.setAttribute("class", "selected-path");
      path.setAttribute("points", points(journey.trajectory.map(p => [
        (Array.isArray(p) ? p[0] : p.x) - b.minX + 3, b.maxY - (Array.isArray(p) ? p[1] : p.y) + 3])));
      scene.insertBefore(path, document.getElementById("vehicle-marker"));
    }
    details.textContent = JSON.stringify({ selected: objectId, feature, movements, failure: fail || null, journey: journey || null }, null, 2);
    details.setAttribute("data-selected", objectId);
  });
  document.getElementById("play-journey").addEventListener("click", function () {
    stopAnimation();
    const selected = details.getAttribute("data-selected");
    const journeys = currentEvidence().journeys;
    const journey = journeys.find(function (j) { return j.stall_id === selected; }) || journeys[0];
    if (!journey || !journey.trajectory || !journey.trajectory.length) return;
    const marker = document.getElementById("vehicle-marker");
    const b = boundsOf(candidates[current]);
    const pad = 3;
    let i = 0;
    marker.setAttribute("visibility", "visible");
    animationTimer = setInterval(function () {
      const p = journey.trajectory[i];
      const xy = Array.isArray(p) ? p : [p.x, p.y];
      marker.setAttribute("cx", String(xy[0] - b.minX + pad));
      marker.setAttribute("cy", String(b.maxY - xy[1] + pad));
      if (i >= journey.trajectory.length - 1) stopAnimation();
      i = Math.min(i + Math.ceil(journey.trajectory.length / 240), journey.trajectory.length - 1);
    }, 40);
  });
  let drag = null;
  scene.addEventListener("mousedown", function (ev) { drag = { x: ev.clientX, y: ev.clientY }; });
  window.addEventListener("mouseup", function () { drag = null; });
  scene.addEventListener("mousemove", function (ev) {
    if (!drag) return;
    view.x += ev.clientX - drag.x;
    view.y += ev.clientY - drag.y;
    drag = { x: ev.clientX, y: ev.clientY };
    scene.style.transform = "translate(" + view.x + "px," + view.y + "px) scale(" + view.scale + ")";
  });
  scene.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    view.scale = Math.max(0.2, Math.min(8, view.scale * (ev.deltaY < 0 ? 1.1 : 0.9)));
    scene.style.transform = "translate(" + view.x + "px," + view.y + "px) scale(" + view.scale + ")";
  }, { passive: false });
  render();
})();
