// Sidebar toggle, background sheen motion, reveal-on-scroll, and button ripple
(function() {
  const sidebar = document.getElementById('sidebar');
  const toggle = document.getElementById('sidebarToggle');
  if (toggle && sidebar) {
    toggle.addEventListener('click', () => {
      sidebar.classList.toggle('collapsed');
      document.body.classList.toggle('sidebar-collapsed');
      localStorage.setItem('sidebar-collapsed', sidebar.classList.contains('collapsed'));
    });

    // Restore previous state
    const wasCollapsed = localStorage.getItem('sidebar-collapsed') === 'true';
    if (wasCollapsed) {
      sidebar.classList.add('collapsed');
      document.body.classList.add('sidebar-collapsed');
    }

  // Recent uploads: preview modal loader
  (function(){
    const list = document.getElementById('recentUploadsList');
    const modalEl = document.getElementById('previewModal');
    const modalBody = document.getElementById('previewModalBody');
    if (!list || !modalEl || !modalBody || !window.bootstrap) return;

    list.addEventListener('click', async (e) => {
      const a = e.target.closest('a[data-preview-url]');
      if (!a) return;
      e.preventDefault();
      const url = a.getAttribute('data-preview-url');
      modalBody.innerHTML = '<div class="text-muted">Loading preview…</div>';
      const modal = new bootstrap.Modal(modalEl);
      modal.show();
      try {
        const resp = await fetch(url, { credentials: 'same-origin' });
        const html = await resp.text();
        modalBody.innerHTML = html;
      } catch (err) {
        modalBody.innerHTML = '<div class="text-danger">Failed to load preview.</div>';
      }
    });
  })();
  }
  // Add page-loaded class for entrance animations
  window.addEventListener('load', () => {
    document.body.classList.add('page-loaded');
  });
  document.addEventListener('DOMContentLoaded', () => {
    // Enable base fade transition
    document.body.classList.add('fade-transition');

    // Smooth internal navigation fade-out
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[href]');
      if (!a) return;
      const url = a.getAttribute('href');
      if (!url) return;
      // Ignore hash links and new tabs
      if (url.startsWith('#') || a.target === '_blank') return;
      // Ignore Bootstrap triggers
      if (a.hasAttribute('data-bs-toggle')) return;
      // Only handle same-origin navigations
      const dest = new URL(url, window.location.href);
      if (dest.origin !== window.location.origin) return;
      e.preventDefault();
      document.body.classList.add('page-leave');
      setTimeout(() => { window.location.href = dest.href; }, 160);
    });
  });

  // Animated background sheen follows pointer
  window.addEventListener('pointermove', (e) => {
    const x = (e.clientX / window.innerWidth) * 100;
    const y = (e.clientY / window.innerHeight) * 100;
    document.documentElement.style.setProperty('--mx', x + '%');
    document.documentElement.style.setProperty('--my', y + '%');
  });

  // Reveal on scroll using IntersectionObserver
  const reveals = document.querySelectorAll('.reveal');
  if ('IntersectionObserver' in window && reveals.length) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('in-view');
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.15 });
    reveals.forEach(el => io.observe(el));
  } else {
    reveals.forEach(el => el.classList.add('in-view'));
  }

  // Button ripple effect
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.btn');
    if (!btn) return;
    const rect = btn.getBoundingClientRect();
    const ripple = document.createElement('span');
    ripple.className = 'ripple';
    const size = Math.max(rect.width, rect.height);
    ripple.style.width = ripple.style.height = size + 'px';
    ripple.style.left = (e.clientX - rect.left - size / 2) + 'px';
    ripple.style.top = (e.clientY - rect.top - size / 2) + 'px';
    btn.appendChild(ripple);
    setTimeout(() => ripple.remove(), 600);
  });

  // Password visibility toggle for auth pages
  document.body.addEventListener('click', (e) => {
    const btn = e.target.closest('.toggle-pass');
    if (!btn) return;
    const selector = btn.getAttribute('data-toggle-pass');
    if (!selector) return;
    const input = document.querySelector(selector);
    if (!input) return;
    const isText = (input.getAttribute('type') || '').toLowerCase() === 'text';
    input.setAttribute('type', isText ? 'password' : 'text');
    const icon = btn.querySelector('i');
    if (icon) {
      icon.classList.toggle('bi-eye');
      icon.classList.toggle('bi-eye-slash');
    }
  });

  // Upload overlay handling with cancel support (AJAX submit + AbortController)
  const uploadForm = document.querySelector('[data-upload-form]');
  const uploadOverlay = document.getElementById('uploadOverlay');
  const cancelBtn = document.getElementById('cancelUploadBtn');
  const cancelPopup = document.getElementById('cancelPopup');
  let uploadAbortController = null;

  function hideOverlay() {
    if (uploadOverlay) uploadOverlay.hidden = true;
    if (cancelPopup) cancelPopup.hidden = true;
  }

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(';').shift();
  }

  if (uploadForm && uploadOverlay) {
    uploadForm.addEventListener('submit', async (e) => {
      // Intercept default submit to allow cancellation
      e.preventDefault();
      if (!window.AbortController) {
        // Fallback: show overlay and let normal submit proceed
        uploadOverlay.hidden = false;
        uploadForm.submit();
        return;
      }

      try {
        uploadOverlay.hidden = false;
        uploadAbortController = new AbortController();
        const formData = new FormData(uploadForm);
        const csrf = formData.get('csrfmiddlewaretoken') || getCookie('csrftoken');
        const resp = await fetch(uploadForm.action || window.location.href, {
          method: 'POST',
          body: formData,
          credentials: 'same-origin',
          headers: csrf ? { 'X-CSRFToken': csrf } : {},
          signal: uploadAbortController.signal,
        });

        // If server redirects after success, follow it
        if (resp.redirected) {
          window.location.href = resp.url;
          return;
        }

        // Otherwise, try to parse and refresh
        const text = await resp.text();
        // Replace body with response to reflect messages if any
        document.open();
        document.write(text);
        document.close();
      } catch (err) {
        if (err.name === 'AbortError') {
          // Upload cancelled by user
          hideOverlay();
        } else {
          hideOverlay();
          alert('Upload failed. Please try again.');
        }
      } finally {
        uploadAbortController = null;
      }
    });

    if (cancelBtn) {
      cancelBtn.addEventListener('click', () => {
        if (!cancelPopup) return;
        cancelPopup.hidden = false;
      });
    }

    if (cancelPopup) {
      cancelPopup.addEventListener('click', (e) => {
        const target = e.target;
        if (!(target instanceof Element)) return;
        const decision = target.getAttribute('data-cancel');
        if (decision === 'no') {
          cancelPopup.hidden = true;
        } else if (decision === 'yes') {
          if (uploadAbortController) {
            try { uploadAbortController.abort(); } catch (_) {}
          }
          hideOverlay();
          // Optional: reset file input so the user can try again immediately
          const fileInputs = uploadForm.querySelectorAll('input[type="file"]');
          fileInputs.forEach(inp => { inp.value = ''; });
        }
        // Clicking backdrop should also close popup without cancelling
        if (target === cancelPopup) {
          cancelPopup.hidden = true;
        }
      });
    }

    // Allow ESC to close the cancel popup without cancelling upload
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && cancelPopup && !cancelPopup.hidden) {
        cancelPopup.hidden = true;
      }
    });
  }
})();
