'use strict';

(() => {
  // ------------------------------ mobile nav -------------------------------
  const toggle = document.getElementById('nav-toggle');
  const links = document.getElementById('nav-links');
  if (toggle && links) {
    toggle.addEventListener('click', () => {
      const open = links.classList.toggle('open');
      toggle.setAttribute('aria-expanded', String(open));
    });
    links.addEventListener('click', (event) => {
      if (event.target instanceof Element && event.target.matches('a')) {
        links.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
      }
    });
  }

  // ------------------------------ sticky border ----------------------------
  const header = document.querySelector('.site-header');
  const onScroll = () => {
    if (header) header.classList.toggle('scrolled', window.scrollY > 8);
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  // ---------------------------- reveal on scroll ---------------------------
  const reveals = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add('visible');
          observer.unobserve(entry.target);
        }
      }
    }, { rootMargin: '0px 0px -40px 0px', threshold: 0.08 });
    reveals.forEach((el) => observer.observe(el));
  } else {
    reveals.forEach((el) => el.classList.add('visible'));
  }

  // ---------------------------- OS detection -------------------------------
  const platform = (() => {
    const ua = navigator.userAgent;
    if (/Mac|iPhone|iPad|iPod/i.test(ua) && !/iPhone|iPad|iPod/.test(ua)) return 'mac';
    if (/Windows/i.test(ua)) return 'windows';
    if (/Linux|X11|Android/i.test(ua) && !/Android/i.test(ua)) return 'linux';
    if (/CrOS/i.test(ua)) return 'linux';
    return null;
  })();

  const osNames = { windows: 'Windows', mac: 'macOS', linux: 'Linux' };
  const osDetected = document.getElementById('os-detected');
  if (osDetected) {
    osDetected.textContent = platform ? `${osNames[platform]} — recommended download is highlighted below` : 'could not be detected — pick any option below';
  }

  const primaryByOs = {
    windows: 'https://github.com/Samiyyan/windcros/releases/latest/download/Windcros-win-x64.exe',
    mac: 'https://github.com/Samiyyan/windcros/releases/latest/download/Windcros-mac-arm64.dmg',
    linux: 'https://github.com/Samiyyan/windcros/releases/latest/download/Windcros-linux-amd64.deb',
  };

  document.querySelectorAll('.dl-card').forEach((card) => {
    const isMatch = platform && card.dataset.os === platform;
    const badge = card.querySelector('.rec');
    if (badge) badge.hidden = !isMatch;
    card.classList.toggle('recommended', Boolean(isMatch));
  });

  document.querySelectorAll('[data-os-download]').forEach((button) => {
    const label = button.querySelector('[data-os-label]');
    if (platform) {
      button.setAttribute('href', primaryByOs[platform]);
      if (label) label.textContent = `Download for ${osNames[platform]}`;
    } else if (label) {
      label.textContent = 'Download Windcros';
    }
    // The hero button scrolls to the download section; nav keeps that behavior too.
  });

  // --------------------------- latest release badge ------------------------
  const versionEl = document.getElementById('latest-version');
  if (versionEl) {
    fetch('https://api.github.com/repos/Samiyyan/windcros/releases/latest')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && typeof data.tag_name === 'string') versionEl.textContent = data.tag_name;
      })
      .catch(() => { /* keep the baked-in version */ });
  }
})();
