/* ============================================================
   FoodShare Platform — Main JavaScript
   Digital Food Donation and Redistribution Platform
   ============================================================ */

'use strict';

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute('content') : '';
}

/* ============================================================
   1. NAVBAR SCROLL EFFECT
   ============================================================ */
(function initNavbarScroll() {
  const navbar = document.querySelector('.navbar');
  if (!navbar) return;

  const onScroll = () => {
    if (window.scrollY > 60) {
      navbar.classList.add('navbar-scrolled');
    } else {
      navbar.classList.remove('navbar-scrolled');
    }
  };

  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll(); // Run once on load
})();

/* ============================================================
   2. AUTO-DISMISS TOAST / FLASH MESSAGES
   ============================================================ */
(function initToasts() {
  // Bootstrap 5 toasts
  const toastEls = document.querySelectorAll('.toast[data-bs-autohide="true"]');
  toastEls.forEach(el => {
    const toast = bootstrap.Toast.getOrCreateInstance(el, { delay: 4500 });
    toast.show();
  });

  // Also auto-hide any .alert elements after 6 seconds
  const alerts = document.querySelectorAll('.alert.auto-dismiss');
  alerts.forEach(alert => {
    setTimeout(() => {
      alert.style.transition = 'opacity 0.5s ease';
      alert.style.opacity = '0';
      setTimeout(() => alert.remove(), 500);
    }, 6000);
  });
})();

/* ============================================================
   3. NOTIFICATION COUNT POLLING
   ============================================================ */
(function initNotificationPolling() {
  const badge = document.getElementById('notif-badge');
  const link = document.getElementById('notif-link');
  if (!badge || !link) return;

  const fetchCount = () => {
    fetch('/api/notifications/unread-count', {
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        const count = data && data.data && data.data.count !== undefined ? data.data.count : 0;
        if (count > 0) {
          badge.textContent = count > 99 ? '99+' : count;
          badge.style.display = 'inline-flex';
        } else {
          badge.style.display = 'none';
        }
      })
      .catch(() => {}); // Silently ignore errors (not logged in, network, etc.)
  };

  fetchCount(); // Immediate call
  setInterval(fetchCount, 60000); // Poll every 60 seconds
})();

/* ============================================================
   4. SMOOTH SCROLL FOR ANCHOR LINKS
   ============================================================ */
(function initSmoothScroll() {
  document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
      const target = document.querySelector(this.getAttribute('href'));
      if (target) {
        e.preventDefault();
        const offset = 80; // Navbar height offset
        const top = target.getBoundingClientRect().top + window.scrollY - offset;
        window.scrollTo({ top, behavior: 'smooth' });
      }
    });
  });
})();

/* ============================================================
   5. SCROLL-TRIGGERED FADE-IN ANIMATIONS
   ============================================================ */
(function initScrollAnimations() {
  const elements = document.querySelectorAll('.fade-in-on-scroll');
  if (!elements.length) return;

  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry, i) => {
      if (entry.isIntersecting) {
        setTimeout(() => {
          entry.target.classList.add('visible');
        }, i * 80); // Stagger by 80ms
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.12 });

  elements.forEach(el => observer.observe(el));
})();

/* ============================================================
   6. IMAGE UPLOAD PREVIEW
   ============================================================ */
(function initImagePreview() {
  const fileInput = document.getElementById('food_image');
  const preview = document.getElementById('imagePreview');
  const previewImg = document.getElementById('previewImg');
  const uploadArea = document.querySelector('.image-upload-area');

  if (!fileInput) return;

  fileInput.addEventListener('change', function () {
    const file = this.files[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = e => {
        if (previewImg) previewImg.src = e.target.result;
        if (preview) preview.style.display = 'block';
      };
      reader.readAsDataURL(file);
    }
  });

  // Drag and drop
  if (uploadArea) {
    uploadArea.addEventListener('dragover', e => {
      e.preventDefault();
      uploadArea.classList.add('drag-over');
    });
    uploadArea.addEventListener('dragleave', () => {
      uploadArea.classList.remove('drag-over');
    });
    uploadArea.addEventListener('drop', e => {
      e.preventDefault();
      uploadArea.classList.remove('drag-over');
      const file = e.dataTransfer.files[0];
      if (file && file.type.startsWith('image/')) {
        fileInput.files = e.dataTransfer.files;
        fileInput.dispatchEvent(new Event('change'));
      }
    });

    // Click to open file dialog
    uploadArea.addEventListener('click', () => fileInput.click());
  }
})();

/* ============================================================
   7. PASSWORD STRENGTH METER
   ============================================================ */
(function initPasswordStrength() {
  const passwordInputs = document.querySelectorAll('input[type="password"][data-strength]');
  passwordInputs.forEach(input => {
    const meterId = input.dataset.strength;
    const bar = document.getElementById(meterId + '-bar');
    const label = document.getElementById(meterId + '-label');
    if (!bar) return;

    input.addEventListener('input', function () {
      const val = this.value;
      const score = getPasswordScore(val);
      const levels = [
        { width: '0%', color: '#e2e8f0', text: '' },
        { width: '20%', color: '#dc2626', text: 'Very Weak' },
        { width: '40%', color: '#f59e0b', text: 'Weak' },
        { width: '60%', color: '#eab308', text: 'Fair' },
        { width: '80%', color: '#3b82f6', text: 'Good' },
        { width: '100%', color: '#16a34a', text: 'Strong' }
      ];
      const level = levels[score];
      bar.style.width = level.width;
      bar.style.backgroundColor = level.color;
      if (label) label.textContent = level.text;
    });
  });

  function getPasswordScore(pwd) {
    if (!pwd) return 0;
    let score = 1;
    if (pwd.length >= 8) score++;
    if (/[A-Z]/.test(pwd)) score++;
    if (/[0-9]/.test(pwd)) score++;
    if (/[^A-Za-z0-9]/.test(pwd)) score++;
    return Math.min(score, 5);
  }
})();

/* ============================================================
   8. DONATION STATUS TRACKER HIGHLIGHT
   ============================================================ */
(function initStatusTracker() {
  const tracker = document.querySelector('.status-tracker');
  if (!tracker) return;

  const currentStatus = tracker.dataset.status;
  const statusOrder = ['posted', 'accepted', 'picked_up', 'delivered', 'completed'];
  const currentIdx = statusOrder.indexOf(currentStatus);

  tracker.querySelectorAll('.tracker-step').forEach((step, idx) => {
    if (idx < currentIdx) {
      step.classList.add('done');
    } else if (idx === currentIdx) {
      step.classList.add('active');
    }
  });
})();

/* ============================================================
   9. LISTINGS FILTER / SEARCH (AJAX)
   ============================================================ */
(function initListingsFilter() {
  const filterForm = document.getElementById('listingsFilterForm');
  if (!filterForm) return;

  let debounceTimer;

  const doFilter = () => {
    const params = new URLSearchParams(new FormData(filterForm));
    const url = filterForm.action || window.location.pathname;

    fetch(url + '?' + params.toString(), {
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    })
      .then(r => r.text())
      .then(html => {
        const parser = new DOMParser();
        const doc = parser.parseFromString(html, 'text/html');
        const newList = doc.getElementById('donationsList');
        const oldList = document.getElementById('donationsList');
        if (newList && oldList) {
          oldList.innerHTML = newList.innerHTML;
          // Re-attach animations
          document.querySelectorAll('.fade-in-on-scroll').forEach(el => {
            el.classList.add('visible');
          });
        }
      })
      .catch(() => {}); // Fall back to full page load on error
  };

  filterForm.querySelectorAll('input, select').forEach(el => {
    el.addEventListener('input', () => {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(doFilter, 400);
    });
    el.addEventListener('change', doFilter);
  });
})();

/* ============================================================
   10. CONFIRM DELETE
   ============================================================ */
(function initConfirmDelete() {
  document.querySelectorAll('[data-confirm]').forEach(el => {
    el.addEventListener('click', function (e) {
      const msg = this.dataset.confirm || 'Are you sure?';
      if (!window.confirm(msg)) {
        e.preventDefault();
        e.stopPropagation();
      }
    });
  });
})();

/* ============================================================
   11. SIDEBAR TOGGLE (MOBILE DASHBOARD)
   ============================================================ */
(function initSidebarToggle() {
  const toggleBtn = document.getElementById('sidebarToggle');
  const sidebar = document.querySelector('.sidebar');
  const overlay = document.getElementById('sidebarOverlay');

  if (!toggleBtn || !sidebar) return;

  const open = () => {
    sidebar.classList.add('show');
    if (overlay) overlay.style.display = 'block';
    document.body.style.overflow = 'hidden';
  };

  const close = () => {
    sidebar.classList.remove('show');
    if (overlay) overlay.style.display = 'none';
    document.body.style.overflow = '';
  };

  toggleBtn.addEventListener('click', () => {
    sidebar.classList.contains('show') ? close() : open();
  });

  if (overlay) overlay.addEventListener('click', close);

  // Close on nav link click (mobile)
  sidebar.querySelectorAll('.nav-link').forEach(link => {
    link.addEventListener('click', () => {
      if (window.innerWidth < 992) close();
    });
  });
})();

/* ============================================================
   12. ANIMATED COUNTER (FOR IMPACT STATS)
   ============================================================ */
(function initCounters() {
  const counters = document.querySelectorAll('[data-count]');
  if (!counters.length) return;

  const observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      const el = entry.target;
      const target = parseInt(el.dataset.count, 10);
      const duration = 1800;
      const start = performance.now();

      const update = (now) => {
        const elapsed = now - start;
        const progress = Math.min(elapsed / duration, 1);
        // Ease out cubic
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = Math.floor(eased * target).toLocaleString();
        if (progress < 1) requestAnimationFrame(update);
        else el.textContent = target.toLocaleString();
      };

      requestAnimationFrame(update);
      observer.unobserve(el);
    });
  }, { threshold: 0.5 });

  counters.forEach(el => observer.observe(el));
})();

/* ============================================================
   13. LEAFLET MAP INITIALIZATION HELPER
   ============================================================ */
window.FoodShareMap = {
  init: function (containerId, lat, lng, zoom) {
    lat = lat || 16.1848;
    lng = lng || 75.6967;
    zoom = zoom || 12;

    if (!document.getElementById(containerId)) return null;

    const map = L.map(containerId, {
      scrollWheelZoom: false,
      zoomControl: true
    }).setView([lat, lng], zoom);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 18
    }).addTo(map);

    return map;
  },

  addDonationMarker: function (map, lat, lng, donationData) {
    if (!map || !lat || !lng) return;

    const icon = L.divIcon({
      className: '',
      html: `<div style="
        background: #16a34a;
        color: white;
        border-radius: 50% 50% 50% 0;
        width: 36px;
        height: 36px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.1rem;
        box-shadow: 0 4px 12px rgba(22,163,74,0.4);
        border: 3px solid white;
        transform: rotate(-45deg);
      "><span style="transform: rotate(45deg)">🍱</span></div>`,
      iconSize: [36, 36],
      iconAnchor: [18, 36],
      popupAnchor: [0, -40]
    });

    const marker = L.marker([lat, lng], { icon }).addTo(map);

    if (donationData) {
      const { title, quantity, deadline, donor, id } = donationData;
      marker.bindPopup(`
        <div style="font-family: 'Inter', sans-serif; min-width: 200px;">
          <strong style="color: #1e293b; font-size: 0.95rem;">${title || 'Food Available'}</strong>
          <div style="color: #64748b; font-size: 0.82rem; margin-top: 4px;">
            <div>🍽 Qty: ${quantity || 'N/A'}</div>
            <div>⏰ Deadline: ${deadline || 'N/A'}</div>
            ${donor ? `<div>👤 ${donor}</div>` : ''}
          </div>
          ${id ? `<a href="/listings/${id}" style="display: block; margin-top: 8px; padding: 4px 10px; background: #16a34a; color: white; border-radius: 6px; text-align: center; font-size: 0.8rem; text-decoration: none;">View Details</a>` : ''}
        </div>
      `);
    }

    return marker;
  },

  loadMapData: function (map) {
    fetch('/api/map/donations', {
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    })
      .then(r => r.ok ? r.json() : null)
      .then(payload => {
        const donations = payload && payload.data ? payload.data.donations : null;
        if (!donations) return;
        donations.forEach(d => {
          if (d.lat && d.lng) {
            FoodShareMap.addDonationMarker(map, d.lat, d.lng, {
              title: d.food_name,
              quantity: d.quantity,
              deadline: d.deadline,
              donor: d.donor_name,
              id: d.id
            });
          }
        });
      })
      .catch(() => {});
  }
};

/* ============================================================
   14. DONATION LOCATION PICKER (ADD DONATION PAGE)
   ============================================================ */
(function initLocationPicker() {
  const mapDiv = document.getElementById('locationPickerMap');
  if (!mapDiv || typeof L === 'undefined') return;

  const latInput = document.getElementById('latitude');
  const lngInput = document.getElementById('longitude');
  const coordDisplay = document.getElementById('coordDisplay');

  const map = FoodShareMap.init('locationPickerMap', 16.1848, 75.6967, 13);
  if (!map) return;

  let marker = null;

  const updateMarker = (lat, lng) => {
    if (marker) map.removeLayer(marker);
    marker = L.marker([lat, lng]).addTo(map);
    if (latInput) latInput.value = lat.toFixed(6);
    if (lngInput) lngInput.value = lng.toFixed(6);
    if (coordDisplay) coordDisplay.textContent = `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
  };

  map.on('click', e => updateMarker(e.latlng.lat, e.latlng.lng));

  // "Use my location" button
  const locBtn = document.getElementById('useMyLocation');
  if (locBtn) {
    locBtn.addEventListener('click', () => {
      if (!navigator.geolocation) {
        alert('Geolocation is not supported by your browser.');
        return;
      }
      navigator.geolocation.getCurrentPosition(
        pos => {
          const { latitude, longitude } = pos.coords;
          map.setView([latitude, longitude], 15);
          updateMarker(latitude, longitude);
        },
        () => alert('Unable to retrieve your location. Please click on the map to set it manually.')
      );
    });
  }
})();

/* ============================================================
   15. GENERAL UTILITIES
   ============================================================ */
window.FoodShareUtils = {
  formatRelativeTime: function (dateStr) {
    const date = new Date(dateStr);
    const now = new Date();
    const diff = now - date;
    const mins = Math.floor(diff / 60000);
    if (mins < 1) return 'Just now';
    if (mins < 60) return `${mins}m ago`;
    const hours = Math.floor(mins / 60);
    if (hours < 24) return `${hours}h ago`;
    const days = Math.floor(hours / 24);
    return `${days}d ago`;
  },

  showToast: function (message, type) {
    type = type || 'success';
    const container = document.querySelector('.toast-container') ||
      (() => {
        const c = document.createElement('div');
        c.className = 'toast-container position-fixed top-0 end-0 p-3';
        c.style.zIndex = '11000';
        document.body.appendChild(c);
        return c;
      })();

    const colors = { success: '#16a34a', danger: '#dc2626', warning: '#f59e0b', info: '#0ea5e9' };
    const icons = { success: '✅', danger: '❌', warning: '⚠️', info: 'ℹ️' };

    const toastEl = document.createElement('div');
    toastEl.className = 'toast align-items-center border-0 show';
    toastEl.style.borderLeft = `4px solid ${colors[type] || colors.info}`;
    toastEl.innerHTML = `
      <div class="d-flex">
        <div class="toast-body d-flex align-items-center gap-2">
          <span>${icons[type] || icons.info}</span>
          <span>${message}</span>
        </div>
        <button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>`;

    container.appendChild(toastEl);
    setTimeout(() => toastEl.remove(), 5000);
  }
};

/* ============================================================
   16. NGO/VOLUNTEER ROLE SHOW ON REGISTER
   ============================================================ */
(function initRoleSelector() {
  const roleInputs = document.querySelectorAll('input[name="role"]');
  const orgField = document.getElementById('organisationField');
  if (!roleInputs.length || !orgField) return;

  const toggle = () => {
    const selected = document.querySelector('input[name="role"]:checked');
    if (selected && selected.value === 'ngo') {
      orgField.style.display = 'block';
    } else {
      orgField.style.display = 'none';
    }
  };

  roleInputs.forEach(r => r.addEventListener('change', toggle));
  toggle(); // Initial state
})();

/* ============================================================
   17. MARK NOTIFICATION READ (INLINE)
   ============================================================ */
(function initMarkRead() {
  document.querySelectorAll('.mark-read-btn').forEach(btn => {
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      const notifId = this.dataset.id;
      const item = this.closest('.notification-item');

      fetch(`/api/notifications/${notifId}/read`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken()
        }
      })
        .then(r => r.json())
        .then(data => {
          if (data.success && item) {
            item.classList.remove('unread');
            this.remove();
          }
        })
        .catch(() => {});
    });
  });
})();

console.info('🍱 FoodShare Platform JS loaded successfully.');
