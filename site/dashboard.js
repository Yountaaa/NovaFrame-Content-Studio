const byId = (id) => document.getElementById(id);
const fmt = (value) => Number(value || 0).toLocaleString("fr-FR");
const dateFmt = (value) => {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? value : new Intl.DateTimeFormat("fr-FR", {dateStyle:"medium",timeStyle:"short",timeZone:"UTC"}).format(parsed) + " UTC";
};
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[char]));
function actionUrl(data, runId) {
  const root = data.repository_url || "";
  const id = String(runId || "").split("-")[0];
  return root && /^\d+$/.test(id) ? `${root}/actions/runs/${id}` : `${root}/actions`;
}
function publishLabel(video) {
  const publications = video.publications || {};
  const statuses = Object.values(publications).map((item) => item?.status);
  if (statuses.includes("published") || video.status === "published") return "Publié";
  if (video.status === "expired") return "Artefact expiré";
  if (video.status === "ready") return "Prêt pour révision";
  if (["quarantined","failed"].includes(video.status)) return "En quarantaine";
  if (video.status === "retrying" || statuses.includes("failed")) return "Nouvel essai requis";
  if (video.status === "script_ready") return "Script prêt";
  if (video.status === "rendering") return "Rendu en cours";
  if (video.status === "queued") return "Sujet sélectionné";
  return "En préparation";
}
function errorSummary(video) {
  const platformFailure = Object.entries(video.publications || {}).find(([, item]) => item?.status === "failed");
  const error = video.error || platformFailure?.[1]?.error;
  if (!error) return "";
  let explanation = String(error);
  if (/quota|rate.?limit|429/i.test(explanation)) explanation = "Limite temporaire de la plateforme atteinte. Le prochain essai attendra la prochaine exécution.";
  else if (/expired|token|oauth|credential/i.test(explanation)) explanation = "Accès de la plateforme à reconnecter ou à renouveler.";
  else if (/ffmpeg|ffprobe|piper/i.test(explanation)) explanation = "Outil de rendu absent ou indisponible. Vérifiez novaframe doctor.";
  return `<small class="video-error">${escapeHtml(explanation)}</small>`;
}
function metricSummary(video) {
  const labels = {viewCount:"vues",views:"vues",likeCount:"j’aime",likes:"j’aime",commentCount:"commentaires",comments:"commentaires",saved:"enregistrements",shares:"partages"};
  const entries = Object.entries(video.metrics || {}).flatMap(([platform, values]) =>
    Object.entries(values || {}).filter(([name, value]) => labels[name] && Number.isFinite(Number(value)))
      .map(([name, value]) => `${platform === "youtube" ? "YT" : "IG"} ${labels[name]} ${fmt(value)}`));
  return entries.length ? entries.slice(0, 4).join(" · ") : "Statistiques officielles à venir";
}
function previewMarkup(video, hosted) {
  const path = escapeHtml(encodeURIComponent(video.path || ""));
  if (video.status === "expired") return `<div class="globe" aria-hidden="true"></div><span class="play-chip">ARTEFACT EXPIRÉ</span>`;
  if (!hosted && path) return `<video controls preload="none" src="../output/${path}" aria-label="Aperçu de ${escapeHtml(video.title)}"></video>`;
  return `<div class="globe" aria-hidden="true"></div><span class="play-chip">APERÇU · 9:16</span>`;
}
function renderGallery(data) {
  const gallery = byId("gallery");
  const videos = data.videos || [];
  const query = (byId("video-search")?.value || "").trim().toLocaleLowerCase("fr-FR");
  const statusFilter = byId("video-status-filter")?.value || "all";
  const filtered = videos.filter((video) => {
    const status = video.status === "published" || Object.values(video.publications || {}).some((p) => p?.status === "published") ? "published" : video.status;
    const matchesText = !query || `${video.title || ""} ${video.source_name || ""}`.toLocaleLowerCase("fr-FR").includes(query);
    return matchesText && (statusFilter === "all" || status === statusFilter);
  });
  byId("video-total").textContent = `${fmt(filtered.length)} / ${fmt(videos.length)} vidéos`;
  if (!videos.length) {
    gallery.innerHTML = `<div class="empty-state"><div class="empty-orbit"><span></span></div><strong>Votre galerie se prépare</strong><p>Les vidéos apparaîtront ici après la première exécution.</p></div>`;
    return;
  }
  if (!filtered.length) {
    gallery.innerHTML = `<div class="empty-state"><strong>Aucun résultat</strong><p>Essayez un autre titre, une autre source ou un autre état.</p></div>`;
    return;
  }
  gallery.innerHTML = filtered.slice(0,12).map((video) => {
    const link = video.publications && Object.values(video.publications).find((entry) => entry && entry.status === "published" && entry.permalink)?.permalink;
    const ctaUrl = link || actionUrl(data, video.run_id);
    const ctaLabel = link ? "Ouvrir la publication ↗" : (data.hosted ? "Télécharger l’artefact ↗" : "Voir la vidéo ↗");
    const duration = video.duration ? `${Math.round(video.duration)} s` : "Durée en attente";
    const sourceDate = video.source_date ? `Source publiée le ${dateFmt(video.source_date)}` : "Date de publication source non fournie";
    const consultedDate = video.consulted_at ? `Consultée le ${dateFmt(video.consulted_at)}` : "Date de consultation inconnue";
    const attempts = Number(video.attempts || 0);
    const publishAttempts = Object.values(video.publications || {}).reduce((sum, item) => sum + Number(item?.attempts || 0), 0);
    return `<article class="video-card"><div class="video-preview">${previewMarkup(video, data.hosted)}</div><div class="video-info"><h3>${escapeHtml(video.title)}</h3><div class="video-tags"><span>${escapeHtml(video.category || "Curiosité")} · ${duration}</span><span class="video-status">${publishLabel(video)}</span></div><small class="video-metrics">${escapeHtml(metricSummary(video))}</small><p class="source-meta"><a href="${escapeHtml(video.source_url || "#")}" target="_blank" rel="noopener noreferrer">Source : ${escapeHtml(video.source_name || "source inconnue")}</a><br>${escapeHtml(sourceDate)}<br>${escapeHtml(consultedDate)}<br>${fmt(attempts)} rendu${attempts === 1 ? "" : "s"} · ${fmt(publishAttempts)} tentative${publishAttempts === 1 ? "" : "s"} de publication</p>${errorSummary(video)}<a href="${escapeHtml(ctaUrl)}" ${link || data.hosted ? 'target="_blank" rel="noopener noreferrer"' : ''}>${ctaLabel}</a></div></article>`;
  }).join("");
}
function renderHistory(data) {
  const history = byId("history");
  const run = data.latest_run;
  if (!run) return;
  const status = run.status === "completed" ? "Terminé" : run.status === "partial" ? "Partiel" : run.status === "blocked" ? "Bloqué" : "En cours";
  const ratio = run.requested_count ? Math.min(100, 100 * Number(run.created_count || 0) / Number(run.requested_count)) : 0;
  byId("latest-state").textContent = status;
  byId("latest-time").textContent = dateFmt(run.finished_at || run.started_at);
  byId("run-count").textContent = `${fmt(run.created_count)} vidéo${Number(run.created_count) === 1 ? "" : "s"} générée${Number(run.created_count) === 1 ? "" : "s"}`;
  byId("run-target").textContent = `Objectif : ${fmt(run.requested_count)}`;
  byId("run-message").textContent = run.error ? explainRunError(run.error) : (run.status === "partial" ? "Production partielle : consultez les sources et les erreurs des vidéos ci-dessous." : "Aucun blocage signalé.");
  byId("run-progress").style.width = `${ratio}%`;
  byId("run-indicator").className = `run-indicator ${run.status === "completed" ? "ok" : run.status === "partial" || run.status === "blocked" ? "warn" : ""}`;
  history.innerHTML = `<div class="history-row"><span class="history-date">${dateFmt(run.started_at)}</span><span>${fmt(run.created_count)} / ${fmt(run.requested_count)} vidéos validées</span><span class="history-status ${run.status === "completed" ? "" : "partial"}">${status}</span></div>`;
}
function explainRunError(error) {
  const text = String(error);
  const match = text.match(/Only (\d+) eligible distinct topics were available for a target of (\d+) videos/i);
  if (match) return `Seulement ${match[1]} sujets vérifiables étaient disponibles sur ${match[2]} demandés.`;
  if (/daily generation cap/i.test(text)) return "Le plafond de production des dernières 24 heures est atteint.";
  if (/feed|URLError|TimeoutError|source/i.test(text)) return "Certaines sources étaient injoignables ou ne fournissaient pas assez de sujets vérifiables.";
  return text;
}
function renderInsights(data) {
  const container = byId("insights");
  const categories = (data.insights?.categories || []).filter((item) => Number(item.sample_count) >= 3).slice(0, 3);
  const formats = (data.insights?.formats || []).filter((item) => Number(item.sample_count) >= 3).slice(0, 3);
  if (!categories.length && !formats.length) {
    container.innerHTML = `<p class="muted">Trois publications avec des statistiques au minimum sont nécessaires pour établir une tendance.</p>`;
    return;
  }
  const rows = [...categories.map((item) => ["Sujet", item]), ...formats.map((item) => ["Format", item])];
  container.innerHTML = rows.map(([kind, item]) => `<div class="insight-row"><span>${kind}</span><strong>${escapeHtml(item.name)}</strong><span>${fmt(item.average_views)} vues en moyenne</span><small>${fmt(item.sample_count)} vidéos observées</small></div>`).join("");
}
async function init() {
  try {
    const response = await fetch("data.json", {cache:"no-store"});
    if (!response.ok) throw new Error("Données pas encore disponibles");
    const data = await response.json();
    const counts = data.counts || {};
    byId("count-created").textContent = fmt(counts.created);
    byId("count-ready").textContent = fmt(counts.ready);
    byId("count-published").textContent = fmt(counts.published);
    byId("count-published-detail").textContent = `${fmt(counts.published_videos)} vidéos diffusées`;
    byId("count-failed").textContent = fmt(counts.failed);
    byId("quota-youtube").textContent = `${fmt(data.limits?.youtube?.published_last_24h)} / ${fmt(data.limits?.youtube?.limit)} · ${fmt(data.limits?.youtube?.remaining)} restantes`;
    byId("quota-instagram").textContent = `${fmt(data.limits?.instagram?.published_last_24h)} / ${fmt(data.limits?.instagram?.limit)} · ${fmt(data.limits?.instagram?.remaining)} restantes`;
    byId("schedule").textContent = `${escapeHtml(data.schedule_utc || "07:25")} UTC · chaque jour`;
    if (data.generation_limit) byId("generation-quota").textContent = `${fmt(data.generation_limit.remaining)} vidéo${Number(data.generation_limit.remaining) === 1 ? "" : "s"} possible${Number(data.generation_limit.remaining) === 1 ? "" : "s"} sur les ${fmt(data.generation_limit.limit)} prévues sur 24 h`;
    const system = byId("system-pill");
    if (data.latest_run?.status === "completed") {
      system.className = "pill ok";
      system.innerHTML = "<i></i> Système prêt";
    } else if (data.latest_run) {
      system.className = "pill warn";
      system.innerHTML = "<i></i> Vérification requise";
    } else {
      system.className = "pill";
      system.innerHTML = "<i></i> En attente du premier lancement";
    }
    for (const [platform, elementId] of [["youtube","youtube-status"],["instagram","instagram-status"]]) {
      const element = byId(elementId);
      if (data.platforms?.[platform]) {
        element.className = "status-badge connected";
        element.textContent = "Configuré";
      }
    }
    byId("actions-link").href = data.repository_url ? `${data.repository_url}/actions` : "#";
    if (data.repository_url) byId("actions-link").target = "_blank";
    renderHistory(data);
    renderInsights(data);
    renderGallery(data);
    byId("video-search").addEventListener("input", () => renderGallery(data));
    byId("video-status-filter").addEventListener("change", () => renderGallery(data));
    byId("updated").textContent = data.generated_at ? `Données réelles de la base · mises à jour ${dateFmt(data.generated_at)}` : "Données réelles de la base · aucune exécution enregistrée";
  } catch (error) {
    byId("system-pill").className = "pill warn";
    byId("system-pill").innerHTML = "<i></i> En attente des données";
    byId("updated").textContent = "Les données réelles du tableau de bord apparaîtront après la première exécution.";
  }
}
init();
