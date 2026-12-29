// Backend when Esti runs as an artifact in Claude.
let db, assets, downloads, sample, lim;
const mem = new Map();
export const platform = {
  name: "claude", saved: false, storesExcel: false,
  async init() {
    const use = n => window.claude.use(n).catch(() => null); [db, assets, downloads, sample] = await Promise.all(["db", "assets", "downloads", "sample"].map(use));
    lim = sample ? await sample.limits().catch(() => null) : null; this.saved = !!db; Object.assign(this.ai, { ready: !!sample, images: lim?.images?.maxCount || 0, web: !!lim?.webSearch });
  },
  put: async (p, d) => { if (!db) return void mem.set(p, d); await db.doc(p).set(d); }, patch: (p, d) => db ? db.doc(p).update(d) : Promise.resolve(mem.set(p, { ...mem.get(p), ...d })), del: p => db ? db.doc(p).delete() : Promise.resolve(mem.delete(p)),
  list: async c => db ? (await db.collection(c).get()).docs.map(s => ({ ...s.data(), id: s.id })) : [],
  watch(c, next, error) { if (!db) { next([], true); return () => {}; } return db.collection(c).limit(1000).onSnapshot(q => next(q.docs.map(s => ({ ...s.data(), id: s.id })), !q.metadata.fromCache), error); },
  upload: async (blob) => { if (!assets || !/pdf|csv/.test(blob.type) || blob.size > 32 * 1048576) return null; return (await assets.upload(blob)).id; },
  fileBytes: async id => { const r = await fetch("/_blob/" + id); if (!r.ok) throw { message: "This file could not be opened. Add it again on the Package tab." }; return new Uint8Array(await r.arrayBuffer()); },
  dropFile: async id => { if (assets && id) await assets.delete(id).catch(() => {}); },
  async save(filename, data) {
    if (!downloads) throw { message: "Downloads are not available in this view. Open Esti in Claude while signed in." };
    try { await downloads.save({ filename, data }); return true; } catch (e) { if (e?.code === "declined") return false; throw { message: e?.code === "host_unavailable" ? "This app cannot save files. Open Esti in a browser on a computer." : e?.code === "rate_limited" ? "A download is already waiting for your answer." : "The file could not be saved. Try again." }; }
  },
  ai: {
    ready: false, images: 0, web: false,
    json: async (input, { signal, images, webSearch, tier } = {}) => { if (!sample) throw { code: "not_granted" }; return sample.json(input, { cache: false, signal, ...(images ? { images } : {}), ...(webSearch ? { webSearch: true } : {}), ...(tier ? { modelTier: tier } : {}) }); },
    text: async (input, { signal, onText } = {}) => { if (!sample) throw { code: "not_granted" }; return sample(input, { cache: false, signal, ...(onText ? { onText: ({ text }) => onText(text) } : {}) }); }
  }
};
