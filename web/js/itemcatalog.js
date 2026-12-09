// SPDX-License-Identifier: AGPL-3.0-or-later
// Folder-based Item catalogue. Reuses Kosha's folder tree and role/access rules.
import { h, mount, icon, get, post, patch, del, toast, fail, dialog, can, store } from './core.js';

const C = { folders: [], byId: new Map(), kids: new Map(), current: null, filter: '', expanded: new Set(store('item-folders') || []) };
const changed = () => window.dispatchEvent(new Event('kosha:changed'));
function pathTo(id) {
  const out = [], seen = new Set(); let f = C.byId.get(id);
  while (f && !seen.has(f.id)) { seen.add(f.id); out.unshift(f); f = C.byId.get(f.parent_id); }
  return out;
}
async function loadFolders() {
  const r = await get('/api/item-catalog');
  C.folders = r.folders; C.byId = new Map(r.folders.map(f => [f.id, f])); C.kids = new Map();
  for (const f of r.folders) { const k = f.parent_id || 0; if (!C.kids.has(k)) C.kids.set(k, []); C.kids.get(k).push(f); }
  if (!C.current || !C.byId.has(C.current)) C.current = (C.kids.get(0) || [])[0]?.id || null;
}
export async function renderItemCatalog(container, [folder], _p, { setTitle }) {
  setTitle('Items'); await loadFolders();
  if (folder && C.byId.has(Number(folder))) C.current = Number(folder);
  for (const f of pathTo(C.current)) C.expanded.add(f.id);
  const tree = h('aside', { class: 'panel', style: { width: '250px', flex: '0 0 250px', padding: '8px', alignSelf: 'flex-start' } });
  const main = h('section', { class: 'panel', style: { flex: '1 1 500px', minWidth: 0, overflow: 'auto' } });
  async function draw() {
    const params = new URLSearchParams(); if (C.current) params.set('folder_id', C.current); if (C.filter) params.set('q', C.filter);
    const r = await get('/api/item-catalog?' + params.toString());
    const crumbs = h('div', { class: 'row small muted', style: { gap: '6px', marginTop: '5px' } },
      ...pathTo(C.current).flatMap((f, i) => [i ? h('span', null, ' / ') : null,
        h('button', { class: 'btn ghost sm', onclick: () => { C.current = f.id; draw(); } }, f.name)].filter(Boolean)));
    const filter = h('input', { class: 'input', type: 'search', placeholder: 'Filter Items in this folder', value: C.filter });
    filter.addEventListener('input', () => { C.filter = filter.value; draw(); });
    const table = r.items.length ? h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, ['Part number', 'Description', 'Type', 'Revision', 'State', 'Files'].map(x => h('th', null, x)))),
      h('tbody', null, r.items.map(it => h('tr', { class: 'clickable', onclick: () => { location.hash = '#/item/' + it.id; } },
        h('td', { class: 'mono' }, it.part_number), h('td', null, it.description || '—'), h('td', null, it.item_type),
        h('td', null, it.revision), h('td', null, h('span', { class: 'chip st-' + it.state }, it.state.replace('_', ' '))),
        h('td', { class: 'num' }, String(it.linked_files))))))
      : h('div', { class: 'empty' }, 'No Items in this folder.');
    mount(main, h('div', { class: 'panel-h', style: { gap: '10px', flexWrap: 'wrap' } },
      h('div', { style: { flex: 1 } }, h('h2', null, 'Items'), crumbs), filter,
      can('engineer') ? h('button', { class: 'btn', onclick: newFolder }, icon('folderPlus', 16), 'New folder') : null,
      can('engineer') ? h('button', { class: 'btn primary', onclick: newItem }, icon('plus', 16), 'New Item') : null, table));
    drawTree();
    history.replaceState(null, '', '#/items/' + (C.current || ''));
  }
  function drawTree() {
    const add = (parent, depth) => (C.kids.get(parent) || []).flatMap(f => {
      const kids = C.kids.get(f.id) || [], open = C.expanded.has(f.id);
      const row = h('div', { class: 'tree-node ' + (f.id === C.current ? 'active' : ''),
        style: { paddingLeft: (6 + depth * 14) + 'px', cursor: 'pointer' } },
        h('button', { class: 'tw', tabindex: '-1', onclick: e => {
          e.stopPropagation(); open ? C.expanded.delete(f.id) : C.expanded.add(f.id);
          store('item-folders', [...C.expanded]); drawTree();
        } }, icon(kids.length ? (open ? 'chevD' : 'chevR') : 'chevR', 14)),
        icon(open && kids.length ? 'folderOpen' : 'folder', 16), h('span', { class: 'ellipsis' }, f.name),
        f.item_count ? h('span', { class: 'cnt' }, f.item_count) : null);
      row.addEventListener('click', () => { C.current = f.id; draw(); });
      return [row, ...(open ? add(f.id, depth + 1) : [])];
    });
    mount(tree, [h('div', { class: 'panel-h' }, h('b', null, 'Item folders')),
      h('button', { class: 'tree-node', style: { width: '100%', border: 0, background: !C.current ? 'var(--sel)' : 'transparent' },
        onclick: () => { C.current = null; draw(); } }, icon('layers', 16), 'All Items'), ...add(0, 0)]);
  }
  function newFolder() {
    const name = h('input', { class: 'input', placeholder: 'Folder name' });
    dialog({ title: 'New Item folder', body: h('div', { class: 'field' }, h('label', null, 'Name'), name),
      actions: [{ label: 'Cancel' }, { label: 'Create', primary: true, onClick: async () => {
        if (!name.value.trim()) return false;
        await post('/api/folders', { name: name.value.trim(), parent_id: C.current });
        await loadFolders(); draw();
      } }] });
  }
  function newItem() {
    const pn = h('input', { class: 'input mono', placeholder: 'Part number' });
    const desc = h('input', { class: 'input', placeholder: 'Description' });
    const type = h('select', { class: 'input' }, h('option', { value: 'part' }, 'Part'), h('option', { value: 'assembly' }, 'Assembly'));
    dialog({ title: 'Create Item', body: h('div', { class: 'col', style: { gap: '10px' } },
      h('div', { class: 'field' }, h('label', null, 'Part number'), pn),
      h('div', { class: 'field' }, h('label', null, 'Description'), desc),
      h('div', { class: 'field' }, h('label', null, 'Type'), type)),
      actions: [{ label: 'Cancel' }, { label: 'Create Item', primary: true, onClick: async () => {
        if (!pn.value.trim()) { toast('Part number is required', 'err'); return false; }
        const x = await post('/api/items', { part_number: pn.value, description: desc.value, item_type: type.value });
        if (C.current) await patch('/api/items/' + x.item.id + '/folder', { folder_id: C.current });
        changed(); location.hash = '#/item/' + x.item.id;
      } }] });
  }
  mount(container, h('div', { class: 'row', style: { gap: '14px', alignItems: 'flex-start', padding: '14px', height: '100%', overflow: 'auto' } }, tree, main));
  await draw();
}

export async function itemLinksPanel(item, reload) {
  const links = await get('/api/items/' + item.id + '/documents');
  const rows = links.links;
  const add = async () => {
    const all = await get('/api/documents?limit=1000');
    const docs = all.documents || [];
    const file = h('select', { class: 'input' }, h('option', { value: '' }, 'Choose file'),
      docs.map(d => h('option', { value: d.id }, d.filename + ' · Rev ' + d.revision + ' · v' + d.latest_version)));
    const role = h('select', { class: 'input' }, [
      ['model_3d', '3D model'], ['drawing', 'Drawing'], ['neutral', 'Neutral format'],
      ['pdf', 'PDF'], ['specification', 'Specification'], ['reference', 'Reference']
    ].map(x => h('option', { value: x[0] }, x[1])));
    const configuration = h('input', { class: 'input', placeholder: 'CAD configuration / execution (optional)' });
    const policy = h('select', { class: 'input' }, h('option', { value: 'latest' }, 'Always use latest version'),
      h('option', { value: 'pinned' }, 'Pin exact version'));
    const version = h('select', { class: 'input', disabled: true }, h('option', { value: '' }, 'Select file first'));
    file.addEventListener('change', async () => {
      if (!file.value) return;
      const d = await get('/api/documents/' + file.value);
      version.replaceChildren(...d.versions.map(v => h('option', { value: v.id }, 'v' + v.version + ' · Rev ' + v.revision + ' · ' + v.by)));
      version.disabled = false;
    });
    policy.addEventListener('change', () => { version.disabled = policy.value !== 'pinned' || !file.value; });
    dialog({ title: 'Link file to ' + item.part_number, wide: true, body: h('div', { class: 'col', style: { gap: '10px' } },
      ...[['File', file], ['Document role', role], ['Configuration / execution', configuration],
        ['Version handling', policy], ['Pinned version', version]].map(([label, el]) =>
        h('div', { class: 'field' }, h('label', null, label), el))),
      actions: [{ label: 'Cancel' }, { label: 'Link file', primary: true, onClick: async () => {
        if (!file.value) { toast('Choose a file', 'err'); return false; }
        if (policy.value === 'pinned' && !version.value) { toast('Choose the exact version', 'err'); return false; }
        await post('/api/items/' + item.id + '/documents', { document_id: Number(file.value), role: role.value,
          configuration: configuration.value, version_policy: policy.value,
          version_id: policy.value === 'pinned' ? Number(version.value) : null });
        toast('File linked', 'ok'); reload();
      } }] });
  };
  return h('section', { class: 'panel' },
    h('div', { class: 'panel-h' }, h('h2', null, 'Linked CAD & documents (' + rows.length + ')'),
      h('span', { class: 'spacer' }),
      can('engineer') ? h('button', { class: 'btn sm', onclick: () => add().catch(fail) }, icon('plus', 14), 'Link file') : null),
    rows.length ? h('table', { class: 'tbl' },
      h('thead', null, h('tr', null, ['File', 'Role', 'Configuration', 'Version rule', 'Effective version', ''].map(x => h('th', null, x)))),
      h('tbody', null, rows.map(x => h('tr', null,
        h('td', null, h('a', { href: '#/doc/' + x.document_id }, x.filename)),
        h('td', null, x.role), h('td', null, x.configuration || '—'),
        h('td', null, x.version_policy === 'pinned' ? 'Pinned' : 'Latest'),
        h('td', null, 'v' + x.effective_version + ' · Rev ' + x.effective_revision),
        h('td', { class: 'num' }, can('engineer') ? h('button', { class: 'btn ghost sm', onclick: async () => {
          if (!confirm('Unlink this file from the Item? The file and its versions will not be deleted.')) return;
          try { await del('/api/item-document-links/' + x.link_id); toast('Link removed', 'ok'); reload(); } catch (e) { fail(e); }
        } }, icon('unlink', 14)) : null)))))
      : h('div', { class: 'empty' }, 'No files explicitly linked to this Item yet.'));
}
