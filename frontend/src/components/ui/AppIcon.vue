<script setup lang="ts">
/**
 * Lightweight inline-SVG icon set (stroke-based, 24x24 viewBox).
 * Use: <AppIcon name="chat" class="w-5 h-5" />
 */
export type IconName =
  | 'logo'
  | 'chat'
  | 'home'
  | 'target'
  | 'sparkles'
  | 'document'
  | 'arrow-right'
  | 'arrow-left'
  | 'chevron-left'
  | 'chevron-right'
  | 'send'
  | 'close'
  | 'pin'
  | 'search'
  | 'layers'
  | 'book'
  | 'user'
  | 'users'
  | 'logout'
  | 'key'
  | 'upload'
  | 'plus'
  | 'trash'
  | 'mail'
  | 'globe'
  | 'compass'
  | 'check'
  | 'lock'
  | 'eye'
  | 'eye-off'
  | 'settings'
  | 'spinner'
  | 'alert'
  | 'folder'
  | 'folder-open'
  | 'folder-plus'
  | 'file'
  | 'chevron'
  | 'edit'
  | 'dots'
  | 'graduation'
  | 'cards'
  | 'quiz'
  | 'book-open'
  | 'rotate'
  | 'chevron-down'
  | 'refresh'
  | 'x-circle'
  | 'download'
  | 'external'
  | 'move'
  | 'clock'
  | 'copy'
  | 'panel-left'
  | 'door-out'
  | 'scope'

withDefaults(defineProps<{ name: IconName }>(), {})
</script>

<template>
  <svg
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <!-- logo: stacked pages + spark -->
    <template v-if="name === 'logo'">
      <path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H14l4 4v9.5A1.5 1.5 0 0 1 16.5 18H6.5A1.5 1.5 0 0 1 5 16.5z" />
      <path d="M14 3v4h4" />
      <path d="M8.5 11.5h6M8.5 14h4" />
      <path d="M18.5 18.5l.7 1.6 1.6.7-1.6.7-.7 1.6-.7-1.6-1.6-.7 1.6-.7z" fill="currentColor" stroke="none" />
    </template>

    <template v-else-if="name === 'chat'">
      <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v8a1.5 1.5 0 0 1-1.5 1.5H9l-4 4v-4H5.5A1.5 1.5 0 0 1 4 13.5z" />
      <path d="M8 8.5h8M8 11h5" />
    </template>

    <template v-else-if="name === 'home'">
      <path d="M4 11.5 12 4l8 7.5" />
      <path d="M6 10v9.5h12V10" />
      <path d="M10 19.5v-5h4v5" />
    </template>

    <template v-else-if="name === 'target'">
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="12" cy="12" r="1" fill="currentColor" stroke="none" />
    </template>

    <template v-else-if="name === 'sparkles'">
      <path d="M12 3.5 13.6 9 19 10.6 13.6 12.2 12 17.7 10.4 12.2 5 10.6 10.4 9z" />
      <path d="M18 4.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8L15.5 7l1.8-.7z" />
    </template>

    <template v-else-if="name === 'document'">
      <path d="M6 4.5A1.5 1.5 0 0 1 7.5 3H14l4 4v11.5A1.5 1.5 0 0 1 16.5 21h-9A1.5 1.5 0 0 1 6 19.5z" />
      <path d="M14 3v4h4" />
      <path d="M9 12h6M9 15h6M9 9h2" />
    </template>

    <template v-else-if="name === 'arrow-right'">
      <path d="M5 12h14M13 6l6 6-6 6" />
    </template>

    <template v-else-if="name === 'arrow-left'">
      <path d="M19 12H5M11 6l-6 6 6 6" />
    </template>

    <template v-else-if="name === 'chevron-left'">
      <path d="M15 6l-6 6 6 6" />
    </template>

    <template v-else-if="name === 'chevron-right'">
      <path d="M9 6l6 6-6 6" />
    </template>

    <template v-else-if="name === 'send'">
      <path d="M5 12 20 4l-5 16-3.5-6.5z" />
      <path d="M11.5 13.5 20 4" />
    </template>

    <template v-else-if="name === 'close'">
      <path d="M6 6l12 12M18 6 6 18" />
    </template>

    <template v-else-if="name === 'pin'">
      <path d="M9 3h6l-1 6 4 3v2H6v-2l4-3z" />
      <path d="M12 14v7" />
    </template>

    <template v-else-if="name === 'search'">
      <circle cx="11" cy="11" r="6.5" />
      <path d="m20 20-3.5-3.5" />
    </template>

    <template v-else-if="name === 'layers'">
      <path d="M12 3 21 8l-9 5-9-5z" />
      <path d="m3 13 9 5 9-5M3 16.5l9 5 9-5" />
    </template>

    <template v-else-if="name === 'book'">
      <path d="M5 5.5A1.5 1.5 0 0 1 6.5 4H11v15.5H6.5A1.5 1.5 0 0 0 5 21z" />
      <path d="M19 5.5A1.5 1.5 0 0 0 17.5 4H13v15.5h4.5A1.5 1.5 0 0 1 19 21z" />
    </template>

    <template v-else-if="name === 'user'">
      <circle cx="12" cy="8" r="4" />
      <path d="M5 20c0-3.3 3.1-6 7-6s7 2.7 7 6" />
    </template>

    <template v-else-if="name === 'users'">
      <circle cx="9" cy="8" r="3.5" />
      <path d="M3 20c0-3 2.7-5.5 6-5.5s6 2.5 6 5.5" />
      <path d="M16 5.2a3.5 3.5 0 0 1 0 6.6M17.5 14.7c2.1.5 3.5 2.2 3.5 4.3" />
    </template>

    <template v-else-if="name === 'logout'">
      <path d="M14 4.5H6.5A1.5 1.5 0 0 0 5 6v12a1.5 1.5 0 0 0 1.5 1.5H14" />
      <path d="M17 8.5 21 12l-4 3.5M21 12H10" />
    </template>

    <template v-else-if="name === 'key'">
      <circle cx="8" cy="14" r="4" />
      <path d="m10.8 11.2 8.2-8.2M16 6l2.5 2.5M14 8l2.5 2.5" />
    </template>

    <template v-else-if="name === 'upload'">
      <path d="M12 16V4M8 8l4-4 4 4" />
      <path d="M5 16v2.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V16" />
    </template>

    <template v-else-if="name === 'plus'">
      <path d="M12 5v14M5 12h14" />
    </template>

    <template v-else-if="name === 'trash'">
      <path d="M4 7h16M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7" />
      <path d="M6 7v12.5A1.5 1.5 0 0 0 7.5 21h9a1.5 1.5 0 0 0 1.5-1.5V7M10 11v6M14 11v6" />
    </template>

    <template v-else-if="name === 'mail'">
      <path d="M4 6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z" />
      <path d="m4.5 7 7.5 6 7.5-6" />
    </template>

    <template v-else-if="name === 'globe'">
      <circle cx="12" cy="12" r="8.5" />
      <path d="M3.5 12h17M12 3.5c2.5 2.3 3.9 5.4 4 8.5-.1 3.1-1.5 6.2-4 8.5-2.5-2.3-3.9-5.4-4-8.5.1-3.1 1.5-6.2 4-8.5z" />
    </template>

    <!-- compass: explore / discover -->
    <template v-else-if="name === 'compass'">
      <circle cx="12" cy="12" r="8.5" />
      <path d="m15.5 8.5-2 5-5 2 2-5z" />
    </template>

    <template v-else-if="name === 'check'">
      <path d="M5 12.5 10 17l9-10" />
    </template>

    <template v-else-if="name === 'lock'">
      <path d="M6.5 10.5h11A1.5 1.5 0 0 1 19 12v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19v-7a1.5 1.5 0 0 1 1.5-1.5z" />
      <path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" />
    </template>

    <template v-else-if="name === 'eye'">
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
      <circle cx="12" cy="12" r="3" />
    </template>

    <template v-else-if="name === 'eye-off'">
      <path d="M4 4l16 16" />
      <path d="M9.6 5.9A9 9 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.8 3.5M6.4 7.6A16 16 0 0 0 2.5 12S6 18.5 12 18.5a9 9 0 0 0 2.5-.4" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
    </template>

    <!--
      settings: a real 6-tooth gear (closed ring, teeth cut into the outline) +
      the hub circle. It used to be a circle with 8 detached radial ticks, which
      read as a SUN at h-4 w-4. Geometry: hub r=3, tooth root r=6.2, tooth tip
      r=9 -> the same 3..21 extent as `upload`/`users` next to it in the Space
      toolbar, so it does not look larger or heavier. 6 teeth, not 8: at 16px the
      1.75 stroke is ~1.17px wide and an 8-tooth notch closes up into mush, while
      a 6-tooth notch keeps ~0.85px of daylight.
    -->
    <template v-else-if="name === 'settings'">
      <path
        d="M10.29 6.04 L10.44 3.14 A9 9 0 0 1 13.56 3.14 L13.71 6.04 A6.2 6.2 0 0 1 16.31 7.54 L18.89 6.21 A9 9 0 0 1 20.46 8.92 L18.02 10.5 A6.2 6.2 0 0 1 18.02 13.5 L20.46 15.08 A9 9 0 0 1 18.89 17.79 L16.31 16.46 A6.2 6.2 0 0 1 13.71 17.96 L13.56 20.86 A9 9 0 0 1 10.44 20.86 L10.29 17.96 A6.2 6.2 0 0 1 7.69 16.46 L5.11 17.79 A9 9 0 0 1 3.54 15.08 L5.98 13.5 A6.2 6.2 0 0 1 5.98 10.5 L3.54 8.92 A9 9 0 0 1 5.11 6.21 L7.69 7.54 A6.2 6.2 0 0 1 10.29 6.04 Z"
      />
      <circle cx="12" cy="12" r="3" />
    </template>

    <template v-else-if="name === 'spinner'">
      <path d="M12 3a9 9 0 1 0 9 9" />
    </template>

    <template v-else-if="name === 'alert'">
      <path d="M12 3.5 21 19H3z" />
      <path d="M12 9.5v4M12 16.2v.1" />
    </template>

    <template v-else-if="name === 'folder'">
      <path d="M4 7.5A1.5 1.5 0 0 1 5.5 6h3.6a1.5 1.5 0 0 1 1.2.6l.9 1.2a1.5 1.5 0 0 0 1.2.6h6.1A1.5 1.5 0 0 1 21 9.9v7.6a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 4 17.5z" />
    </template>

    <!-- folder-open: an open folder (front flap angled out) -->
    <template v-else-if="name === 'folder-open'">
      <path d="M4 7.5A1.5 1.5 0 0 1 5.5 6h3.6a1.5 1.5 0 0 1 1.2.6l.9 1.2a1.5 1.5 0 0 0 1.2.6h5.1A1.5 1.5 0 0 1 19 9.9v1.1" />
      <path d="M3.3 19h13.4a1 1 0 0 0 .96-.73l1.7-6A1 1 0 0 0 18.4 11H7.6a1 1 0 0 0-.96.73l-1.7 6A1 1 0 0 1 4 18.5z" />
    </template>

    <template v-else-if="name === 'folder-plus'">
      <path d="M4 7.5A1.5 1.5 0 0 1 5.5 6h3.6a1.5 1.5 0 0 1 1.2.6l.9 1.2a1.5 1.5 0 0 0 1.2.6h6.1A1.5 1.5 0 0 1 21 9.9v7.6a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 4 17.5z" />
      <path d="M12 11.5v5M9.5 14h5" />
    </template>

    <template v-else-if="name === 'file'">
      <path d="M7 4.5A1.5 1.5 0 0 1 8.5 3H14l4 4v12.5A1.5 1.5 0 0 1 16.5 21h-8A1.5 1.5 0 0 1 7 19.5z" />
      <path d="M14 3v4h4" />
    </template>

    <!-- chevron: small right caret used for tree expand toggles (rotate via class) -->
    <template v-else-if="name === 'chevron'">
      <path d="M9 6l6 6-6 6" />
    </template>

    <template v-else-if="name === 'edit'">
      <path d="M4 16.5V20h3.5L18 9.5 14.5 6z" />
      <path d="M13 7.5 16.5 11" />
    </template>

    <template v-else-if="name === 'dots'">
      <circle cx="12" cy="5.5" r="1.2" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />
      <circle cx="12" cy="18.5" r="1.2" fill="currentColor" stroke="none" />
    </template>

    <!-- graduation: mortarboard (study) -->
    <template v-else-if="name === 'graduation'">
      <path d="M3 9.5 12 5l9 4.5-9 4.5z" />
      <path d="M7 11.5v4c0 1.1 2.2 2 5 2s5-.9 5-2v-4" />
      <path d="M21 9.5v5" />
    </template>

    <!-- cards: stacked flashcards -->
    <template v-else-if="name === 'cards'">
      <path d="M7 8.5A1.5 1.5 0 0 1 8.5 7h9A1.5 1.5 0 0 1 19 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 7 17.5z" />
      <path d="M5 15.5A1.5 1.5 0 0 1 3.5 14v-8A1.5 1.5 0 0 1 5 4.5h8" />
    </template>

    <!-- quiz: checklist / questions -->
    <template v-else-if="name === 'quiz'">
      <path d="M6 4.5A1.5 1.5 0 0 1 7.5 3H14l4 4v11.5A1.5 1.5 0 0 1 16.5 21h-9A1.5 1.5 0 0 1 6 19.5z" />
      <path d="M14 3v4h4" />
      <path d="m8.5 12 1.2 1.2 2.3-2.4M8.5 16.5l1.2 1.2 2.3-2.4M14.5 12.5h2M14.5 16.5h2" />
    </template>

    <!-- book-open: study guide -->
    <template v-else-if="name === 'book-open'">
      <path d="M12 6.5C10.5 5.5 8.5 5 6 5a1 1 0 0 0-1 1v11a1 1 0 0 0 1 1c2.5 0 4.5.5 6 1.5" />
      <path d="M12 6.5C13.5 5.5 15.5 5 18 5a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1c-2.5 0-4.5.5-6 1.5" />
      <path d="M12 6.5v13" />
    </template>

    <!-- rotate: flip card -->
    <template v-else-if="name === 'rotate'">
      <path d="M4 12a8 8 0 0 1 13.7-5.6L20 8" />
      <path d="M20 4v4h-4" />
      <path d="M20 12a8 8 0 0 1-13.7 5.6L4 16" />
      <path d="M4 20v-4h4" />
    </template>

    <template v-else-if="name === 'refresh'">
      <path d="M20 11a8 8 0 0 0-14.3-4.4L4 8" />
      <path d="M4 4v4h4" />
      <path d="M4 13a8 8 0 0 0 14.3 4.4L20 16" />
      <path d="M20 20v-4h-4" />
    </template>

    <template v-else-if="name === 'chevron-down'">
      <path d="M6 9l6 6 6-6" />
    </template>

    <template v-else-if="name === 'x-circle'">
      <circle cx="12" cy="12" r="8.5" />
      <path d="M9 9l6 6M15 9l-6 6" />
    </template>

    <!-- download: tray with a down arrow -->
    <template v-else-if="name === 'download'">
      <path d="M12 4v10M8 10l4 4 4-4" />
      <path d="M5 16v2.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V16" />
    </template>

    <!-- external: open in a new tab -->
    <template v-else-if="name === 'external'">
      <path d="M14 4h6v6M20 4l-8 8" />
      <path d="M18 13.5V18a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4.5" />
    </template>

    <!-- move: four-way arrows -->
    <template v-else-if="name === 'move'">
      <path d="M12 3v18M3 12h18" />
      <path d="M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3" />
    </template>

    <!-- clock: pending/queued -->
    <template v-else-if="name === 'clock'">
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </template>

    <!-- copy: overlapping sheets (copy-to-clipboard) -->
    <template v-else-if="name === 'copy'">
      <path d="M9 9.5A1.5 1.5 0 0 1 10.5 8h7A1.5 1.5 0 0 1 19 9.5v9a1.5 1.5 0 0 1-1.5 1.5h-7A1.5 1.5 0 0 1 9 18.5z" />
      <path d="M6 15.5A1.5 1.5 0 0 1 4.5 14V5.5A1.5 1.5 0 0 1 6 4h8A1.5 1.5 0 0 1 15.5 5.5" />
    </template>

    <!-- panel-left: sidebar toggle (rectangle with a left rail) -->
    <template v-else-if="name === 'panel-left'">
      <path d="M4 6.5A1.5 1.5 0 0 1 5.5 5h13A1.5 1.5 0 0 1 20 6.5v11a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z" />
      <path d="M9.5 5v14" />
    </template>

    <!--
      door-out: a doorway (with a knob) and an arrow stepping out to the right —
      "leave this space". Deliberately NOT `logout`: the knob and the taller,
      full-height panel keep the two apart when both sit in the same menu.
    -->
    <template v-else-if="name === 'door-out'">
      <path d="M12.5 3.5h-6A1.5 1.5 0 0 0 5 5v14a1.5 1.5 0 0 0 1.5 1.5h6" />
      <path d="M9.5 12v.01" />
      <path d="M16 8l4 4-4 4M20 12h-7.5" />
    </template>

    <!-- scope: a focus frame (four corner brackets) around a target — the chat scope chip -->
    <template v-else-if="name === 'scope'">
      <path d="M4 9V6.5A2.5 2.5 0 0 1 6.5 4H9M15 4h2.5A2.5 2.5 0 0 1 20 6.5V9M20 15v2.5a2.5 2.5 0 0 1-2.5 2.5H15M9 20H6.5A2.5 2.5 0 0 1 4 17.5V15" />
      <circle cx="12" cy="12" r="3.2" />
      <path d="M12 12v.01" />
    </template>
  </svg>
</template>
