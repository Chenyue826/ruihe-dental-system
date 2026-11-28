<script setup lang="ts">
import { icons } from './icons';
defineProps<{ name: string }>();
</script>
<template><svg class="icon" viewBox="0 0 24 24" aria-hidden="true" v-html="icons[name] || icons.file"></svg></template>
