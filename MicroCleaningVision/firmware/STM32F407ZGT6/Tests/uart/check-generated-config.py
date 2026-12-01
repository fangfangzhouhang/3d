"""Check the actual CubeMX and HAL settings used by the UART port."""
from pathlib import Path
import re


def check_tokens(source, *tokens):
    for token in tokens:
        assert token in source, token


def verify(project):
    ioc, = project.glob("*.ioc")
    settings = dict(line.split("=", 1) for line in ioc.read_text().splitlines() if "=" in line)
    expected = {
        "PC10.Signal": "USART3_TX",
        "PC11.Signal": "USART3_RX",
        "USART3.BaudRate": "115200",
        "USART3.WordLength": "WORDLENGTH_8B",
        "USART3.Parity": "PARITY_NONE",
        "USART3.StopBits": "STOPBITS_1",
        "Dma.RequestsNb": "2",
        "Dma.USART3_RX.0.Instance": "DMA1_Stream1",
        "Dma.USART3_RX.0.Mode": "DMA_CIRCULAR",
        "Dma.USART3_TX.1.Instance": "DMA1_Stream3",
        "Dma.USART3_TX.1.Mode": "DMA_NORMAL",
    }
    for key, value in expected.items():
        assert settings.get(key) == value, key
    assert all(ip not in settings.values() for ip in ("USART1", "SDIO", "DCMI"))
    assert all(key not in settings for key in ("PA9.Signal", "PA10.Signal"))
    print("PASS .ioc assigns only USART3 with PC10/PC11 and the required DMA streams")

    core = project / "Core/Src"
    usart = (core / "usart.c").read_text()
    check_tokens(usart, "huart3.Instance = USART3;", "GPIO_PIN_10|GPIO_PIN_11",
                 "GPIO_AF7_USART3", "HAL_GPIO_Init(GPIOC,",
                 "huart3.Init.BaudRate = 115200;", "huart3.Init.WordLength = UART_WORDLENGTH_8B;",
                 "huart3.Init.Parity = UART_PARITY_NONE;", "huart3.Init.StopBits = UART_STOPBITS_1;",
                 "huart3.Init.HwFlowCtl = UART_HWCONTROL_NONE;", "huart3.Init.Mode = UART_MODE_TX_RX;",
                 "__HAL_LINKDMA(uartHandle,hdmarx,hdma_usart3_rx);",
                 "__HAL_LINKDMA(uartHandle,hdmatx,hdma_usart3_tx);",
                 "HAL_NVIC_SetPriority(USART3_IRQn, 2, 0);")
    for state, stream, mode, direction, priority in (
        ("rx", "DMA1_Stream1", "DMA_CIRCULAR", "DMA_PERIPH_TO_MEMORY", "DMA_PRIORITY_HIGH"),
        ("tx", "DMA1_Stream3", "DMA_NORMAL", "DMA_MEMORY_TO_PERIPH", "DMA_PRIORITY_MEDIUM"),
    ):
        handle = "hdma_usart3_" + state
        check_tokens(usart, f"{handle}.Instance = {stream};",
                     f"{handle}.Init.Channel = DMA_CHANNEL_4;",
                     f"{handle}.Init.Mode = {mode};", f"{handle}.Init.Direction = {direction};",
                     f"{handle}.Init.PeriphDataAlignment = DMA_PDATAALIGN_BYTE;",
                     f"{handle}.Init.MemDataAlignment = DMA_MDATAALIGN_BYTE;",
                     f"{handle}.Init.Priority = {priority};")
    print("PASS HAL USART3 is 115200 8N1 and links byte DMA RX Circular / TX Normal on Channel 4")

    dma = (core / "dma.c").read_text()
    check_tokens(dma, "__HAL_RCC_DMA1_CLK_ENABLE();",
                 "HAL_NVIC_SetPriority(DMA1_Stream1_IRQn, 2, 0);",
                 "HAL_NVIC_SetPriority(DMA1_Stream3_IRQn, 3, 0);")
    irq = (core / "stm32f4xx_it.c").read_text()
    for handler, first, second in (
        ("DMA1_Stream1", "UartRx_CheckDmaIrq();", "HAL_DMA_IRQHandler(&hdma_usart3_rx);"),
        ("DMA1_Stream3", "", "HAL_DMA_IRQHandler(&hdma_usart3_tx);"),
        ("USART3", "UartRx_CheckUartIrq();", "HAL_UART_IRQHandler(&huart3);"),
    ):
        bodies = re.findall(r"void " + handler + r"_IRQHandler\(void\)\s*\{([^}]+)\}", irq)
        assert len(bodies) == 1, handler
        body = bodies[0]
        assert second in body, handler
        if first:
            assert first in body and body.index(first) < body.index(second), handler
    check_tokens((core / "main.c").read_text(), "MX_USART3_UART_Init();")
    assert not re.search(r"USART1_IRQHandler|DMA2_Stream[27]_IRQHandler", irq)
    print("PASS IRQ, HAL dispatch order and startup bind USART3/DMA1 exactly once")


if __name__ == "__main__":
    verify(Path(__file__).resolve().parents[2])
