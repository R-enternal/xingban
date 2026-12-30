<script setup>
import { computed } from 'vue';

const props = defineProps({ text: {type:String, required:true} });
// Keep ambiguous dates, page counts and links intact. Preserve every source character for copying.
const parts = computed(() => {
  const tokens = /https?:\/\/[^\s]+|第\s*\d+\/\d+\s*页|\d+\/\d+\/\d+|(?<![\w./])(\d{1,6})\/([1-9]\d{0,5})(?![\w./])|(?<=[a-zA-Z0-9)])\^(-?\d{1,3})(?![\d.])/g;
  const result = [];
  let start = 0;
  for (const m of props.text.matchAll(tokens)) {
    if (!m[1] && !m[3]) continue;
    result.push({raw:props.text.slice(start,m.index)}, {raw:m[0], top:m[1], bottom:m[2], power:m[3]});
    start = m.index + m[0].length;
  }
  result.push({raw:props.text.slice(start)});
  return result;
});
</script>
<template>
  <template v-for="(piece,i) in parts" :key="i">
    <span v-if="piece.top" class="fraction" :aria-label="piece.raw"><span>{{ piece.top }}</span><span class="symbol">/</span><span>{{ piece.bottom }}</span></span>
    <sup v-else-if="piece.power"><span class="symbol">^</span>{{ piece.power }}</sup>
    <template v-else>{{ piece.raw }}</template>
  </template>
</template>
<style scoped>
.fraction {display:inline-flex;flex-direction:column;text-align:center;vertical-align:middle;line-height:1.15;font-variant-numeric:tabular-nums;margin:3px .12em;font-weight:600;}
.fraction span:first-child {border-bottom:1.5px solid currentColor;padding:0 .16em .08em;}
.symbol {font-size:0;line-height:0;}
</style>
