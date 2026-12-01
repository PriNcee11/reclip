import { test } from 'node:test';
import assert from 'node:assert/strict';
import '../shared.js';

const S = globalThis.ReclipShared;

test('player frames: big http iframes, no banners or ad hosts', () => {
  assert.ok(S.isPlayerFrame({ src: 'https://video.playerrecord.cfd/e/y6x41rf4woaj', width: 640, height: 360 }));
  assert.ok(!S.isPlayerFrame({ src: 'javascript:window.location.replace(x)', width: 640, height: 360 }));
  assert.ok(!S.isPlayerFrame({ src: 'https://ads.example/banner', width: 300, height: 250 }));
  assert.ok(!S.isPlayerFrame({ src: 'https://player.example/e/1', width: 120, height: 600 }));
  assert.ok(!S.isPlayerFrame({ src: 'https://tpc.googlesyndication.com/x', width: 640, height: 360 }));
  assert.ok(!S.isPlayerFrame({ src: undefined, width: 640, height: 360 }));
});

test('requests: playlists and whole files, never segments', () => {
  assert.equal(S.classifyRequest('https://o3.cdn.cc/file/1/tok/uuid/master.m3u8', 'xmlhttprequest'), 'hls');
  assert.equal(S.classifyRequest('https://cdn.example/v/manifest.mpd?x=1', 'xmlhttprequest'), 'dash');
  assert.equal(S.classifyRequest('https://cdn.example/clip.mp4?token=a', 'media'), 'file');
  assert.equal(S.classifyRequest('https://cdn.example/clip.mp4', 'image'), null);
  assert.equal(S.classifyRequest('https://cdn.example/seg-12.ts', 'xmlhttprequest'), null);
  assert.equal(S.classifyRequest('https://cdn.example/chunk.m4s', 'media'), null);
  assert.equal(S.classifyRequest('blob:https://x/1', 'media'), null);
  assert.equal(S.classifyRequest('https://lh3.googleusercontent.com/d/abc=d', 'xmlhttprequest'), null);
});

test('headers: only Referer, Origin and User-Agent', () => {
  const h = S.pickHeaders([
    { name: 'Referer', value: 'https://video.playerrecord.cfd/' },
    { name: 'origin', value: 'https://video.playerrecord.cfd' },
    { name: 'User-Agent', value: 'Mozilla/5.0' },
    { name: 'Cookie', value: 'session=secret' },
  ]);
  assert.deepEqual(h, {
    Referer: 'https://video.playerrecord.cfd/', Origin: 'https://video.playerrecord.cfd', 'User-Agent': 'Mozilla/5.0',
  });
  assert.deepEqual(S.pickHeaders(undefined), {});
});

test('candidates: players, videos, page, then streams (playlists first)', () => {
  const scan = {
    url: 'https://site.example/post',
    players: ['https://video.playerrecord.cfd/e/y6x41rf4woaj'],
    videos: ['https://cdn.example/direct.mp4', 'https://video.playerrecord.cfd/e/y6x41rf4woaj'],
  };
  const streams = [
    { url: 'https://cdn.example/clip.mp4', kind: 'file', seen: 1 },
    { url: 'https://cdn.example/video/video.m3u8', kind: 'hls', seen: 3, headers: { Referer: 'https://p/' } },
    { url: 'https://cdn.example/master.m3u8', kind: 'hls', seen: 2, headers: { Referer: 'https://p/' } },
  ];
  const c = S.buildCandidates(scan, streams);
  assert.deepEqual(c.map(x => [x.kind, x.url]), [
    ['player', 'https://video.playerrecord.cfd/e/y6x41rf4woaj'],
    ['video', 'https://cdn.example/direct.mp4'],
    ['page', 'https://site.example/post'],
    ['stream', 'https://cdn.example/master.m3u8'],
    ['stream', 'https://cdn.example/video/video.m3u8'],
    ['stream', 'https://cdn.example/clip.mp4'],
  ]);
  assert.deepEqual(c[3].headers, { Referer: 'https://p/' });
  assert.deepEqual(S.buildCandidates(null, []), []);
});

test('badge count', () => {
  assert.equal(S.videoCount({ players: ['a'], videos: ['b'] }, []), 2);
  assert.equal(S.videoCount({ players: [], videos: [] }, [{}, {}]), 1);
  assert.equal(S.videoCount(null, []), 0);
});

test('file names', () => {
  assert.equal(S.safeFilename('a/b: c?.mp4', 'x.mp4'), 'a b c .mp4');
  assert.equal(S.safeFilename('', 'x.mp4'), 'x.mp4');
  assert.equal(S.safeFilename('...hidden.mp4', 'x.mp4'), 'hidden.mp4');
});

test('weak titles: generic names, file names from the URL and ids', () => {
  const cdn = 'https://cdn.example/content6/u/compressed_watermark_16778_u_83750994106.mp4';
  assert.ok(S.isWeakTitle('compressed_watermark_16778_u_83750994106', cdn));
  assert.ok(S.isWeakTitle('e41da2c0-78f0-48d6-b285-5207b48250ae_1000179536'));
  assert.ok(S.isWeakTitle('clip', 'https://cdn.example/v/clip.mp4?token=1'));
  assert.ok(S.isWeakTitle('master'));
  assert.ok(S.isWeakTitle('Embedded video'));
  assert.ok(S.isWeakTitle(''));
  assert.ok(!S.isWeakTitle('IosuaTCG - Se filtra FLOWING FIST ENTERO'));
  assert.ok(!S.isWeakTitle('Sunset 2024 timelapse'));
});

test('page titles: no site name or counter, nothing for a section', () => {
  assert.equal(S.cleanPageTitle('Inicio / X'), '');
  assert.equal(S.cleanPageTitle('(3) Home / X'), '');
  assert.equal(S.cleanPageTitle('Pepe en X: "Mirad esto" / X'), 'Pepe en X: "Mirad esto"');
  assert.equal(S.cleanPageTitle('Mi vídeo de prueba - YouTube'), 'Mi vídeo de prueba');
  assert.equal(S.cleanPageTitle('Canal - Un título largo que no es el nombre de ningún sitio web'),
    'Canal - Un título largo que no es el nombre de ningún sitio web');
});

test('download title: yt-dlp first, then the clicked element, then the page', () => {
  const cdn = 'https://cdn.example/content/u/compressed_watermark_1_u_2.mp4';
  assert.equal(S.pickTitle({ title: 'Un buen título', url: 'https://x.com/a/status/1', kind: 'page', clicked: 'otro', pageTitle: 'P q / S' }), 'Un buen título');
  assert.equal(S.pickTitle({ title: 'compressed_watermark_1_u_2', url: cdn, kind: 'video', pageTitle: 'Lunes de playa - Galería' }), 'Lunes de playa');
  assert.equal(S.pickTitle({ title: 'soVjrobcG123', url: 'https://video.twimg.com/a/pl/soVjrobcG123.m3u8', kind: 'stream', clicked: 'Texto del tuit', pageTitle: 'Inicio / X' }), 'Texto del tuit');
  assert.equal(S.pickTitle({ title: 'Bueno pero stream', url: 'https://cdn/x.m3u8', kind: 'stream', pageTitle: 'Inicio / X' }), 'Bueno pero stream');
  assert.equal(S.pickTitle({ title: 'abc123456', url: cdn, kind: 'player', clicked: 'Play', pageTitle: '' }), 'abc123456');
});

test('clipboard: the copied link, alone or inside some text', () => {
  assert.equal(S.clipboardUrl('  https://youtu.be/abc?t=3 \n'), 'https://youtu.be/abc?t=3');
  assert.equal(S.clipboardUrl('Mira esto: https://x.com/a/status/1. ¡Qué bueno!'), 'https://x.com/a/status/1');
  assert.equal(S.clipboardUrl('(https://example.com/v/1)'), 'https://example.com/v/1');
  assert.equal(S.clipboardUrl('solo texto'), '');
  assert.equal(S.clipboardUrl('ftp://example.com/a.mp4'), '');
  assert.equal(S.clipboardUrl(''), '');
  assert.equal(S.clipboardUrl(undefined), '');
});
