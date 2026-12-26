//! Runs a TFLite network with Google's LiteRT library through its C interface (litert/c/*.h of version 2.5.0), which is
//! all that the phone loads of it.

use std::ffi::{c_char, c_int, c_void, CString};
use std::path::{Path, PathBuf};
use std::ptr::null_mut;
use std::sync::Arc;

use libloading::Library;

type Result<T> = std::result::Result<T, String>;
type Handle = *mut c_void;

const PROCESSOR: c_int = 1;
const READ: c_int = 0;
const WRITE: c_int = 1;

/// LiteRtRankedTensorType: the element type, a byte with the rank, eight sizes and eight strides.
#[repr(C)]
#[derive(Clone, Copy, Default)]
struct TensorType {
    element: c_int,
    rank: u32,
    sizes: [i32; 8],
    strides: [u32; 8],
}

impl TensorType {
    fn shape(&self) -> Vec<usize> {
        let rank = (self.rank & 0x7f) as usize;
        self.sizes[..rank.min(8)]
            .iter()
            .map(|&size| size.max(0) as usize)
            .collect()
    }
}

struct Api(Library);

/// Calls a function of the library that answers with a status.
macro_rules! call {
    ($api:expr, $name:ident ( $($value:expr => $type:ty),* $(,)? )) => {{
        let name = stringify!($name);
        let status = unsafe {
            let function = $api.0.get::<unsafe extern "C" fn($($type),*) -> c_int>(name.as_bytes());
            function.map_err(|e| e.to_string())?($($value),*)
        };
        match status {
            0 => Ok(()),
            _ => Err(format!("{name}: {status}")),
        }
    }};
}

impl Api {
    fn free(&self, name: &str, handle: Handle) {
        if handle.is_null() {
            return;
        }
        unsafe {
            if let Ok(function) = self.0.get::<unsafe extern "C" fn(Handle)>(name.as_bytes()) {
                function(handle);
            }
        }
    }
}

struct Buffer {
    api: Arc<Api>,
    handle: Handle,
    shape: Vec<usize>,
}

impl Buffer {
    fn length(&self) -> usize {
        self.shape.iter().product()
    }

    fn with<T>(&self, mode: c_int, work: impl FnOnce(*mut T)) -> Result<()> {
        let mut memory: *mut c_void = null_mut();
        call!(self.api, LiteRtLockTensorBuffer(self.handle => Handle, &mut memory => *mut *mut c_void, mode => c_int))?;
        work(memory.cast());
        call!(self.api, LiteRtUnlockTensorBuffer(self.handle => Handle))
    }

    /// `T` is a 32 bit number, as every input and output of these networks.
    fn write<T: Copy>(&self, values: &[T]) -> Result<()> {
        if values.len() != self.length() || size_of::<T>() != 4 {
            return Err("an input has another size".into());
        }
        self.with(WRITE, |memory: *mut T| unsafe {
            memory.copy_from_nonoverlapping(values.as_ptr(), values.len());
        })
    }

    fn read(&self) -> Result<Vec<f32>> {
        let mut values = vec![0.0f32; self.length()];
        self.with(READ, |memory: *mut f32| unsafe {
            memory.copy_to_nonoverlapping(values.as_mut_ptr(), values.len());
        })?;
        Ok(values)
    }
}

impl Drop for Buffer {
    fn drop(&mut self) {
        self.api.free("LiteRtDestroyTensorBuffer", self.handle);
    }
}

/// A network of a file with the memory for its inputs and outputs.
pub struct Part {
    index: usize,
    inputs: Vec<Buffer>,
    outputs: Vec<Buffer>,
}

impl Part {
    /// The place of the input whose shape fits.
    pub fn input(&self, fits: impl Fn(&[usize]) -> bool) -> Result<usize> {
        let place = self.inputs.iter().position(|b| fits(&b.shape));
        place.ok_or_else(|| "an input is not there".into())
    }

    pub fn shape(&self, input: usize) -> &[usize] {
        &self.inputs[input].shape
    }

    pub fn write<T: Copy>(&self, input: usize, values: &[T]) -> Result<()> {
        self.inputs[input].write(values)
    }
}

/// A file of networks, ready to run on the processor.
pub struct Network {
    api: Arc<Api>,
    environment: Handle,
    model: Handle,
    options: Handle,
    compiled: Handle,
}

/// The payload of the options lies in memory that Rust has made.
unsafe extern "C" fn free_text(text: *mut c_void) {
    drop(CString::from_raw(text.cast()));
}

/// Where LiteRT keeps the weights in the order in which it computes with them. It maps this file instead of holding a
/// copy in memory.
fn cache(model: &Path) -> PathBuf {
    beside(model, ".xnnwc")
}

/// A file made from `model`. Its name begins with the model's, so download.rs deletes both together.
pub fn beside(model: &Path, ending: &str) -> PathBuf {
    let mut name = model.as_os_str().to_owned();
    name.push(ending);
    name.into()
}

fn plain(path: &Path) -> Result<&str> {
    path.to_str().ok_or_else(|| "missing".into())
}

impl Network {
    pub fn open(library: &Path, file: &Path, threads: usize, cached: bool) -> Result<Self> {
        let api = unsafe { Library::new(library) }.map_err(|e| e.to_string())?;
        let mut network = Self {
            api: Arc::new(Api(api)),
            environment: null_mut(),
            model: null_mut(),
            options: null_mut(),
            compiled: null_mut(),
        };
        let api = network.api.clone();
        let name = CString::new(plain(file)?).map_err(|e| e.to_string())?;
        call!(api, LiteRtCreateEnvironment(0 => c_int, null_mut() => Handle, &mut network.environment => *mut Handle))?;
        call!(api, LiteRtCreateModelFromFile(network.environment => Handle, name.as_ptr() => *const c_char, &mut network.model => *mut Handle))?;
        call!(api, LiteRtCreateOptions(&mut network.options => *mut Handle))?;
        call!(api, LiteRtSetOptionsHardwareAccelerators(network.options => Handle, PROCESSOR => c_int))?;
        let mut text = format!("num_threads = {threads}\n");
        if cached {
            text += &format!("weight_cache_file_path = {:?}\n", plain(&cache(file))?);
        }
        let text = CString::new(text).map_err(|e| e.to_string())?.into_raw();
        let mut processor: Handle = null_mut();
        call!(api, LiteRtCreateOpaqueOptions(
            c"xnnpack".as_ptr() => *const c_char,
            text.cast() => Handle,
            free_text => unsafe extern "C" fn(*mut c_void),
            &mut processor => *mut Handle,
        ))?;
        call!(api, LiteRtAddOpaqueOptions(network.options => Handle, processor => Handle))?;
        call!(api, LiteRtCreateCompiledModel(
            network.environment => Handle,
            network.model => Handle,
            network.options => Handle,
            &mut network.compiled => *mut Handle,
        ))?;
        Ok(network)
    }

    fn signature(&self, index: usize) -> Result<Handle> {
        let mut signature: Handle = null_mut();
        call!(self.api, LiteRtGetModelSignature(self.model => Handle, index => usize, &mut signature => *mut Handle))?;
        Ok(signature)
    }

    /// The names of the networks in the file, in their order.
    pub fn names(&self) -> Result<Vec<String>> {
        let mut count = 0usize;
        call!(self.api, LiteRtGetNumModelSignatures(self.model => Handle, &mut count => *mut usize))?;
        (0..count)
            .map(|index| {
                let signature = self.signature(index)?;
                let mut name: *const c_char = std::ptr::null();
                call!(self.api, LiteRtGetSignatureKey(signature => Handle, &mut name => *mut *const c_char))?;
                let name = unsafe { std::ffi::CStr::from_ptr(name) };
                Ok(name.to_string_lossy().into_owned())
            })
            .collect()
    }

    pub fn part(&self, index: usize) -> Result<Part> {
        let api = &self.api;
        let signature = self.signature(index)?;
        let (mut inputs, mut outputs) = (0usize, 0usize);
        call!(api, LiteRtGetNumSignatureInputs(signature => Handle, &mut inputs => *mut usize))?;
        call!(api, LiteRtGetNumSignatureOutputs(signature => Handle, &mut outputs => *mut usize))?;
        let buffer = |tensor: Handle, needs: Handle| {
            let mut kind = TensorType::default();
            call!(api, LiteRtGetRankedTensorType(tensor => Handle, &mut kind => *mut TensorType))?;
            let mut handle: Handle = null_mut();
            call!(api, LiteRtCreateManagedTensorBufferFromRequirements(
                self.environment => Handle,
                &kind => *const TensorType,
                needs => Handle,
                &mut handle => *mut Handle,
            ))?;
            Ok::<_, String>(Buffer {
                api: api.clone(),
                handle,
                shape: kind.shape(),
            })
        };
        let inputs = (0..inputs).map(|input| {
            let (mut tensor, mut needs): (Handle, Handle) = (null_mut(), null_mut());
            call!(api, LiteRtGetSignatureInputTensorByIndex(signature => Handle, input => usize, &mut tensor => *mut Handle))?;
            call!(api, LiteRtGetCompiledModelInputBufferRequirements(self.compiled => Handle, index => usize, input => usize, &mut needs => *mut Handle))?;
            buffer(tensor, needs)
        });
        let outputs = (0..outputs).map(|output| {
            let (mut tensor, mut needs): (Handle, Handle) = (null_mut(), null_mut());
            call!(api, LiteRtGetSignatureOutputTensorByIndex(signature => Handle, output => usize, &mut tensor => *mut Handle))?;
            call!(api, LiteRtGetCompiledModelOutputBufferRequirements(self.compiled => Handle, index => usize, output => usize, &mut needs => *mut Handle))?;
            buffer(tensor, needs)
        });
        Ok(Part {
            index,
            inputs: inputs.collect::<Result<_>>()?,
            outputs: outputs.collect::<Result<_>>()?,
        })
    }

    /// Computes the part and returns its first output.
    pub fn run(&self, part: &Part) -> Result<Vec<f32>> {
        let mut inputs: Vec<Handle> = part.inputs.iter().map(|b| b.handle).collect();
        let mut outputs: Vec<Handle> = part.outputs.iter().map(|b| b.handle).collect();
        call!(self.api, LiteRtRunCompiledModel(
            self.compiled => Handle,
            part.index => usize,
            inputs.len() => usize,
            inputs.as_mut_ptr() => *mut Handle,
            outputs.len() => usize,
            outputs.as_mut_ptr() => *mut Handle,
        ))?;
        part.outputs.first().ok_or("no output")?.read()
    }
}

impl Drop for Network {
    fn drop(&mut self) {
        self.api.free("LiteRtDestroyCompiledModel", self.compiled);
        self.api.free("LiteRtDestroyOptions", self.options);
        self.api.free("LiteRtDestroyModel", self.model);
        self.api.free("LiteRtDestroyEnvironment", self.environment);
    }
}
