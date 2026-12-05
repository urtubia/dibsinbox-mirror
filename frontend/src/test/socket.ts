/** In-memory WebSocket for tests: records sent frames and lets the test push server frames. */
export class FakeSocket {
  static CONNECTING = 0
  static OPEN = 1
  static CLOSING = 2
  static CLOSED = 3
  static instances: FakeSocket[] = []

  readyState = FakeSocket.CONNECTING
  sent: Record<string, unknown>[] = []
  onopen: (() => void) | null = null
  onmessage: ((e: { data: string }) => void) | null = null
  onclose: (() => void) | null = null
  url: string

  constructor(url: string) {
    this.url = url
    FakeSocket.instances.push(this)
    queueMicrotask(() => {
      if (this.readyState !== FakeSocket.CONNECTING) return
      this.readyState = FakeSocket.OPEN
      this.onopen?.()
    })
  }

  send(data: string) {
    this.sent.push(JSON.parse(data))
  }

  close() {
    this.readyState = FakeSocket.CLOSED
    this.onclose?.()
  }

  /** Deliver a frame from the server. */
  receive(message: object) {
    this.onmessage?.({ data: JSON.stringify(message) })
  }

  static latest() {
    return FakeSocket.instances.at(-1)!
  }
}
