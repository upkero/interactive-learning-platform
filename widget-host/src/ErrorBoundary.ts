import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children?: ReactNode;
  onError: (error: unknown) => void;
}
interface State { failed: boolean }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false };
  static getDerivedStateFromError(): State { return { failed: true }; }
  componentDidCatch(error: Error, _info: ErrorInfo): void { this.props.onError(error); }
  render(): ReactNode { return this.state.failed ? null : this.props.children; }
}
