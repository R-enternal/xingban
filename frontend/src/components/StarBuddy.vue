<script setup>
import { computed, useId } from 'vue';

const props = defineProps({
  size: { type: Number, default: 96 },
  // idle：眨眼微笑；happy：眯眼大笑；think：眼睛往上看、嘴巴变成小圆（正在想答案）
  mood: { type: String, default: 'idle' },
  // 是否上下漂浮
  float: { type: Boolean, default: false },
});

// 同一页面会同时出现好几个小星星，渐变的 id 必须每个实例各不相同。
const uid = useId();
const bodyId = `${uid}-body`;
const haloId = `${uid}-halo`;

// 圆角五角星：外径 84、内径 47，顶点圆角 15、内凹圆角 13（由脚本按圆弧倒角算出）。
const STAR =
  'M87.1 45.4A15 15 0 0 1 112.9 45.4L124.8 65.2A13 13 0 0 1 133 71.2L155.6 76.4A15 15 0 0 1 163.5 100.9L148.3 118.4A13 13 0 0 1 145.2 128L147.2 151.1A15 15 0 0 1 126.4 166.2L105.1 157.2A13 13 0 0 1 94.9 157.2L73.6 166.2A15 15 0 0 1 52.8 151.1L54.8 128A13 13 0 0 1 51.7 118.4L36.5 100.9A15 15 0 0 1 44.4 76.4L67 71.2A13 13 0 0 1 75.2 65.2Z';

const floating = computed(() => (props.float ? 'is-float' : ''));
</script>

<template>
  <svg
    class="buddy"
    :class="[floating, { tiny: size < 60 }]"
    :data-mood="mood"
    :style="{ width: `${size}px`, height: `${size}px` }"
    viewBox="0 0 200 200"
    aria-hidden="true"
  >
    <defs>
      <linearGradient :id="bodyId" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#ffe990" />
        <stop offset="1" stop-color="#ffab26" />
      </linearGradient>
      <radialGradient :id="haloId">
        <stop offset="0" stop-color="#ffd75e" stop-opacity="0.6" />
        <stop offset="1" stop-color="#ffd75e" stop-opacity="0" />
      </radialGradient>
    </defs>

    <circle class="halo" cx="100" cy="106" r="98" :fill="`url(#${haloId})`" />
    <ellipse class="shadow" cx="100" cy="191" rx="44" ry="7" />

    <g class="body">
      <path class="edge" :d="STAR" transform="translate(0 8)" />
      <path class="plate" :d="STAR" :fill="`url(#${bodyId})`" />
      <ellipse class="shine" cx="76" cy="62" rx="24" ry="11" transform="rotate(-30 76 62)" />

      <g class="face">
        <ellipse class="cheek" cx="68" cy="121" rx="9" ry="5.5" />
        <ellipse class="cheek" cx="132" cy="121" rx="9" ry="5.5" />

        <g class="eyes-open">
          <g class="eye">
            <ellipse cx="81" cy="104" rx="7.2" ry="9" />
            <circle cx="78.6" cy="100.8" r="2.8" fill="#fff" />
            <circle cx="83.4" cy="106.8" r="1.3" fill="#fff" opacity="0.7" />
          </g>
          <g class="eye">
            <ellipse cx="119" cy="104" rx="7.2" ry="9" />
            <circle cx="116.6" cy="100.8" r="2.8" fill="#fff" />
            <circle cx="121.4" cy="106.8" r="1.3" fill="#fff" opacity="0.7" />
          </g>
        </g>

        <g class="eyes-happy">
          <path d="M73 106q8-13 16 0" />
          <path d="M111 106q8-13 16 0" />
        </g>

        <path class="mouth-smile" d="M91 121q9 9 18 0" />
        <g class="mouth-happy">
          <path d="M86 120q14 18 28 0Z" />
          <path class="tongue" d="M94 128q6 6 12 0Z" />
        </g>
        <ellipse class="mouth-think" cx="105" cy="124" rx="4.5" ry="5.5" />
      </g>

      <path class="spark s1" d="M168 28l3.4 9.6L181 41l-9.6 3.4L168 54l-3.4-9.6L155 41l9.6-3.4Z" />
      <path class="spark s2" d="M27 60l2.6 7.4 7.4 2.6-7.4 2.6L27 80l-2.6-7.4L17 70l7.4-2.6Z" />
    </g>
  </svg>
</template>

<style scoped>
.buddy {
  display: block;
  flex: none;
  overflow: visible;
  --ink: #4a2c3f;
}

.halo {
  opacity: var(--buddy-halo, 0.75);
  transition: opacity 0.5s var(--ease);
}

.shadow {
  fill: rgba(20, 30, 70, 0.16);
  transform-box: fill-box;
  transform-origin: center;
}

html[data-age-mode='teen'] .shadow {
  fill: rgba(0, 0, 0, 0.45);
}

.edge {
  fill: #f58a00;
}

.shine {
  fill: #fff;
  opacity: 0.42;
}

.cheek {
  fill: #ff7a9a;
  opacity: 0.5;
}

.eyes-open ellipse,
.mouth-happy path:not(.tongue),
.mouth-think {
  fill: var(--ink);
}

.eye,
.eyes-open {
  transform-box: fill-box;
  transform-origin: center;
}

.eye {
  animation: buddy-blink 5.2s ease-in-out infinite;
}

.eyes-happy path,
.mouth-smile {
  fill: none;
  stroke: var(--ink);
  stroke-linecap: round;
}

.eyes-happy path {
  stroke-width: 6.5;
}

.mouth-smile {
  stroke-width: 4;
}

.tongue {
  fill: #ff7a9a;
}

.eyes-happy,
.mouth-happy,
.mouth-think {
  opacity: 0;
}

.eyes-open,
.eyes-happy,
.mouth-smile,
.mouth-happy,
.mouth-think {
  transition: opacity 0.18s var(--ease);
}

.buddy[data-mood='happy'] .eyes-open,
.buddy[data-mood='happy'] .mouth-smile,
.buddy[data-mood='think'] .mouth-smile {
  opacity: 0;
}

/* 思考时眼珠往右上抬，像在抬头想办法 */
.buddy[data-mood='think'] .eyes-open {
  transform: translate(3px, -4px);
}

.eyes-open {
  transition: transform 0.25s var(--ease);
}

.buddy[data-mood='happy'] .eyes-happy,
.buddy[data-mood='happy'] .mouth-happy {
  opacity: 1;
}

.buddy[data-mood='think'] .mouth-think {
  opacity: 1;
}

.spark {
  fill: var(--spark, #fff8dc);
  transform-box: fill-box;
  transform-origin: center;
  animation: buddy-spark 2.8s ease-in-out infinite;
}

.s2 {
  animation-delay: -1.4s;
}

.tiny .spark {
  display: none;
}

.body {
  transform-box: fill-box;
  transform-origin: 50% 60%;
}

.is-float .body {
  animation: buddy-float 3.8s ease-in-out infinite;
}

.is-float .shadow {
  animation: buddy-shadow 3.8s ease-in-out infinite;
}

@keyframes buddy-blink {
  0%,
  93%,
  99%,
  100% {
    transform: scaleY(1);
  }
  95%,
  97% {
    transform: scaleY(0.08);
  }
}

@keyframes buddy-float {
  0%,
  100% {
    transform: translateY(0) rotate(-2deg);
  }
  50% {
    transform: translateY(-8px) rotate(2deg);
  }
}

@keyframes buddy-shadow {
  0%,
  100% {
    transform: scale(1);
    opacity: 1;
  }
  50% {
    transform: scale(0.86);
    opacity: 0.55;
  }
}

@keyframes buddy-spark {
  0%,
  100% {
    transform: scale(0.55) rotate(0deg);
    opacity: 0.35;
  }
  50% {
    transform: scale(1) rotate(24deg);
    opacity: 1;
  }
}
</style>
