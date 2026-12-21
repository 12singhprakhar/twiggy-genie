import { StrictMode, useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter, Link, Route, Routes } from "react-router"
import {
  Box, Button, ChakraProvider, Container, Flex, Heading, Spinner, Text, defaultSystem,
} from "@chakra-ui/react"
import { api } from "./api"

type Status = "checking" | "ready" | "database" | "offline"
const messages: Record<Status, string> = {
  checking: "Checking services…",
  ready: "All services operational",
  database: "Database check failed",
  offline: "API unavailable",
}

function StatusPage() {
  const [attempt, setAttempt] = useState(0)
  const [status, setStatus] = useState<Status>("checking")
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    async function check(): Promise<Status> {
      if (!await api.probe("/health", signal).catch(() => false)) return "offline"
      return await api.probe("/ready", signal).catch(() => false) ? "ready" : "database"
    }
    void check().then(result => {
      if (!signal.aborted) setStatus(result)
    })
    return () => controller.abort()
  }, [attempt])

  const pending = status === "checking"
  return (
    <Box as="main" pt={{ base: "12", md: "24" }}>
      <Text color="teal.700" fontWeight="bold" letterSpacing="widest" fontSize="xs">
        SERVICE STATUS
      </Text>
      <Heading as="h1" size="3xl" my="4" aria-live="polite">{messages[status]}</Heading>
      <Box bg="white" borderWidth="1px" rounded="xl" px="6" my="8">
        {["FastAPI", "PostgreSQL"].map((name, index) => {
          const skipped = index === 1 && status === "offline"
          const ok = status === "ready" || (index === 0 && status === "database")
          return (
            <Flex key={name} justify="space-between" py="5" align="center"
              borderTopWidth={index ? "1px" : "0"}>
              <Text fontWeight="medium">{name}</Text>
              {pending ? <Spinner size="sm" /> :
                <Text color={skipped ? "gray.600" : ok ? "teal.700" : "red.700"}>
                  {skipped ? "Unchecked" : ok ? "Connected" : "Unavailable"}
                </Text>}
            </Flex>
          )
        })}
      </Box>
      <Button colorPalette="teal" disabled={pending} onClick={() => {
        setStatus("checking")
        setAttempt(value => value + 1)
      }}>Check again</Button>
    </Box>
  )
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ChakraProvider value={defaultSystem}>
      <BrowserRouter>
        <Box minH="100vh" bg="#f7f8f5" color="#16332f">
          <Container maxW="2xl" py="8" px="6">
            <Flex as="header" align="center" justify="space-between">
              <Text fontWeight="bold" fontSize="xl"><Link to="/">Twiggy Genie</Link></Text>
              <Text fontSize="sm" color="gray.600">Development</Text>
            </Flex>
            <Routes>
              <Route path="/" element={<StatusPage />} />
              <Route path="*" element={<Link to="/">Page unavailable. Return to status</Link>} />
            </Routes>
          </Container>
        </Box>
      </BrowserRouter>
    </ChakraProvider>
  </StrictMode>,
)
