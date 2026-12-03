import type { TopicNodeOut } from "@/entities/document";

export type TopicNode = TopicNodeOut;

export function collectLeafTopicIds(
  topics: TopicNode[],
  ids: Set<string> = new Set()
): Set<string> {
  for (const topic of topics) {
    if (topic.children.length === 0) {
      ids.add(topic.id);
    } else {
      collectLeafTopicIds(topic.children, ids);
    }
  }
  return ids;
}

export function findTopicById(
  topics: TopicNode[],
  id: string
): TopicNode | undefined {
  for (const topic of topics) {
    if (topic.id === id) return topic;
    const match = findTopicById(topic.children, id);
    if (match) return match;
  }
}

export function getTopicSelectionState(
  topic: TopicNode,
  selectedIds: Set<string>
): "checked" | "indeterminate" | "unchecked" {
  const leafIds = collectLeafTopicIds([topic]);
  const selectedCount = [...leafIds].filter((id) => selectedIds.has(id)).length;

  if (selectedCount === leafIds.size) return "checked";
  return selectedCount > 0 ? "indeterminate" : "unchecked";
}

export function toggleTopicSelection(
  selectedIds: Set<string>,
  topic: TopicNode,
  checked: boolean
): Set<string> {
  const next = new Set(selectedIds);
  for (const id of collectLeafTopicIds([topic])) {
    if (checked) next.add(id);
    else next.delete(id);
  }
  return next;
}

/**
 * Get a flat list of all visible nodes (for keyboard navigation).
 * Only includes nodes that are not hidden inside collapsed parents.
 */
export function getVisibleNodes(
  topics: TopicNode[],
  expandedIds: Set<string>,
  depth = 0,
  parentId: string | null = null
): Array<{ topic: TopicNode; depth: number; parentId: string | null }> {
  const visible: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }> = [];

  for (const topic of topics) {
    visible.push({ topic, depth, parentId });

    if (topic.children.length > 0 && expandedIds.has(topic.id)) {
      visible.push(
        ...getVisibleNodes(topic.children, expandedIds, depth + 1, topic.id)
      );
    }
  }

  return visible;
}

/**
 * Toggle expanded state of a topic.
 */
export function toggleExpanded(
  expandedIds: Set<string>,
  topicId: string
): Set<string> {
  const newExpandedIds = new Set(expandedIds);
  if (newExpandedIds.has(topicId)) {
    newExpandedIds.delete(topicId);
  } else {
    newExpandedIds.add(topicId);
  }
  return newExpandedIds;
}

/**
 * Alias for toggleExpanded for backward compatibility.
 */
export const toggleExpandedFn = toggleExpanded;

/**
 * Find the index of a topic in the visible nodes list by ID.
 */
export function findVisibleNodeIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>,
  topicId: string
): number {
  return visibleNodes.findIndex((node) => node.topic.id === topicId);
}

/**
 * Get the next visible node index (for ArrowDown).
 */
export function getNextVisibleIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>,
  currentIndex: number
): number {
  return Math.min(currentIndex + 1, visibleNodes.length - 1);
}

/**
 * Get the previous visible node index (for ArrowUp).
 */
export function getPreviousVisibleIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>,
  currentIndex: number
): number {
  return Math.max(currentIndex - 1, 0);
}

/**
 * Get the first visible node index (for Home).
 */
export function getFirstVisibleIndex(
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  _visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>
): number {
  return 0;
}

/**
 * Get the last visible node index (for End).
 */
export function getLastVisibleIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>
): number {
  return visibleNodes.length - 1;
}

/**
 * Get the parent node index of a given visible node.
 */
export function getParentVisibleIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>,
  currentIndex: number
): number {
  const currentNode = visibleNodes[currentIndex];
  if (currentNode.parentId === null) return currentIndex;

  // Find the parent node in the visible nodes
  for (let i = currentIndex - 1; i >= 0; i--) {
    if (visibleNodes[i].topic.id === currentNode.parentId) {
      return i;
    }
  }
  return currentIndex;
}

/**
 * Get the first child node index of a given visible node.
 */
export function getFirstChildVisibleIndex(
  visibleNodes: Array<{
    topic: TopicNode;
    depth: number;
    parentId: string | null;
  }>,
  currentIndex: number
): number {
  const currentNode = visibleNodes[currentIndex];
  // The first child would be at the next index if it exists and has depth + 1
  const nextIndex = currentIndex + 1;
  if (
    nextIndex < visibleNodes.length &&
    visibleNodes[nextIndex].depth === currentNode.depth + 1
  ) {
    return nextIndex;
  }
  return currentIndex;
}
